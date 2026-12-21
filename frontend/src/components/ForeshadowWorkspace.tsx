import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, ForeshadowEntry, ForeshadowView, Project } from "../types";
import { ForeshadowTimeline } from "./ForeshadowTimeline";
import { UndoToast } from "./UndoToast";

interface ForeshadowProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  readOnly: boolean;
}

/** Create reversible ledger rows and resolve due foreshadowing with confirmation. */
export function ForeshadowWorkspace({ project, api, chapter, readOnly }: ForeshadowProps) {
  const [items, setItems] = useState<ForeshadowView[]>([]);
  const [chapters, setChapters] = useState<ChapterMetadata[]>(chapter ? [chapter] : []);
  const [type, setType] = useState("事件");
  const [excerpt, setExcerpt] = useState("");
  const [expectedStart, setExpectedStart] = useState("");
  const [notes, setNotes] = useState("");
  const [confirming, setConfirming] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [undo, setUndo] = useState<{ message: string; run: () => Promise<void> } | null>(null);
  const [undoBusy, setUndoBusy] = useState(false);
  const reload = useCallback(async () => {
    try { setItems(await api.listForeshadows(project.projectId, chapter?.id)); }
    catch (err) { setError(messageOf(err, "伏笔台账读取失败。")); }
  }, [api, chapter?.id, project.projectId]);
  useEffect(() => { setUndo(null); void reload(); }, [reload]);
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

  const create = async () => {
    if (!chapter || !excerpt.trim() || readOnly) { setError("请选择章节并填写原文埋点摘录。"); return; }
    setBusy(true); setError("");
    const start = expectedStart ? Number(expectedStart) : null;
    try {
      await api.createForeshadow(project.projectId, {
        type, plantedChapterId: chapter.id, plantedExcerpt: excerpt.trim(),
        expectedVolume: chapter.volume, expectedChapterStart: start, expectedChapterEnd: start,
        importance: "中", notes,
      });
      setExcerpt(""); setExpectedStart(""); setNotes(""); await reload();
    } catch (err) { setError(messageOf(err, "伏笔创建失败，请核对摘录和预计章序。")); }
    finally { setBusy(false); }
  };
  const resolve = async (id: string) => {
    if (!chapter || readOnly) return;
    setBusy(true);
    try { await api.resolveForeshadow(project.projectId, id, chapter.id); setConfirming(""); await reload(); }
    catch (err) { setError(messageOf(err, "伏笔回收失败。")); }
    finally { setBusy(false); }
  };
  const remove = async (id: string) => {
    if (readOnly) return;
    const removed = items.find((item) => item.entry.id === id)?.entry ?? null;
    setBusy(true);
    setError("");
    try {
      await api.deleteForeshadow(project.projectId, id);
      setConfirming("");
      if (removed) {
        setUndo({
          message: `已删除伏笔「${removed.plantedExcerpt}」`,
          run: async () => {
            await restoreForeshadow(api, project.projectId, removed);
            await reload();
          },
        });
      }
      await reload();
    } catch (err) { setError(messageOf(err, "伏笔删除失败。")); }
    finally { setBusy(false); }
  };
  const runUndo = async () => {
    if (!undo || undoBusy || readOnly) return;
    setUndoBusy(true);
    setError("");
    try {
      await undo.run();
      setUndo(null);
    } catch (err) {
      setError(messageOf(err, "撤销删除失败，请稍后重试。"));
    } finally {
      setUndoBusy(false);
    }
  };
  return <section className="s1-section"><h4>伏笔台账</h4><p className="s1-hint">埋点摘录必须能在所选章节的同一段落反查；回收以当前选中章为准。</p>
    <div className="s1-foreshadow-form"><select aria-label="伏笔类型" value={type} onChange={(e) => setType(e.target.value)}>
      {["事件", "人物", "物品", "地点", "其他"].map((value) => <option key={value}>{value}</option>)}</select>
      <input aria-label="预计回收章" type="number" min="1" placeholder="预计回收章（可选）"
        value={expectedStart} onChange={(e) => setExpectedStart(e.target.value)} /></div>
    <textarea aria-label="埋点摘录" placeholder="粘贴当前章节中的原文摘录" value={excerpt} onChange={(e) => setExcerpt(e.target.value)} />
    <input aria-label="伏笔备注" placeholder="备注（可选）" value={notes} onChange={(e) => setNotes(e.target.value)} />
    <button type="button" className="primary-button" disabled={busy || !chapter || readOnly} onClick={() => void create()}>登记伏笔</button>
    {error && <p className="bible-error" role="alert">{error}</p>}
    {undo && <UndoToast inline message={undo.message} busy={undoBusy}
      onUndo={() => void runUndo()} onDismiss={() => setUndo(null)} />}
    <ForeshadowTimeline items={items} chapters={chapters} />
    <ForeshadowList items={items} confirming={confirming} readOnly={readOnly} onConfirm={setConfirming}
      onResolve={(id) => void resolve(id)} onDelete={(id) => void remove(id)} />
  </section>;
}

interface ListProps {
  items: ForeshadowView[];
  confirming: string;
  readOnly: boolean;
  onConfirm: (value: string) => void;
  onResolve: (id: string) => void;
  onDelete: (id: string) => void;
}

function ForeshadowList({ items, confirming, readOnly, onConfirm, onResolve, onDelete }: ListProps) {
  if (items.length === 0) return <p className="s1-empty">尚未登记伏笔。</p>;
  return <ul className="s1-foreshadow-list">{items.map((view) => {
    const entry = view.entry;
    const resolveKey = `resolve:${entry.id}`;
    const deleteKey = `delete:${entry.id}`;
    return <li key={entry.id} className={view.due ? "is-due" : ""}><header><strong>{entry.type} · {entry.plantedExcerpt}</strong>
      <span>{entry.status}{view.due && <em>待回收</em>}</span></header>
      <p>埋点：{entry.plantedChapterId} / 段落 {view.plantedParagraph ?? "未定位"} · 预计：{entry.expectedVolume || "未设置"}
        {entry.expectedChapterStart && ` 第${entry.expectedChapterStart}章`}</p>
      {entry.notes && <p>{entry.notes}</p>}<div className="s1-actions">
        {entry.status === "未回收" && (confirming === resolveKey
          ? <button type="button" className="primary-button" onClick={() => onResolve(entry.id)}>确认回收到本章</button>
          : <button type="button" className="secondary-button" disabled={readOnly} onClick={() => onConfirm(resolveKey)}>回收</button>)}
        {confirming === deleteKey
          ? <button type="button" className="danger-button" onClick={() => onDelete(entry.id)}>确认删除</button>
          : <button type="button" className="link-button" disabled={readOnly} onClick={() => onConfirm(deleteKey)}>删除</button>}
        {(confirming === resolveKey || confirming === deleteKey) &&
          <button type="button" className="link-button" onClick={() => onConfirm("")}>取消</button>}
      </div></li>;
  })}</ul>;
}

async function restoreForeshadow(api: WorkbenchApi, projectId: string, entry: ForeshadowEntry) {
  const restored = await api.createForeshadow(projectId, {
    type: entry.type,
    plantedChapterId: entry.plantedChapterId,
    plantedExcerpt: entry.plantedExcerpt,
    entityRefs: entry.entityRefs,
    expectedVolume: entry.expectedVolume,
    expectedChapterStart: entry.expectedChapterStart,
    expectedChapterEnd: entry.expectedChapterEnd,
    importance: entry.importance,
    notes: entry.notes,
  });
  if (entry.status === "已回收" && entry.resolvedChapterId && restored?.entry?.id) {
    await api.resolveForeshadow(projectId, restored.entry.id, entry.resolvedChapterId);
  }
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}
