import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterCard,
  ChapterCardInput,
  ChapterCardStatus,
  ChapterMetadata,
  OutlineDocument,
  Project,
} from "../types";
import { ModalWindow } from "./ModalWindow";
import { PlanningDockShell } from "./PlanningDockShell";

const STATUS_OPTIONS: ChapterCardStatus[] = ["规划中", "写作中", "已完成"];

interface OutlinePanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  chapters: ChapterMetadata[];
  readOnly?: boolean;
  /** P1-4：停靠在左栏资料槽（配合 onExpand）。 */
  docked?: boolean;
  /** 停靠但被其他策划对象占用时隐藏（保持挂载以保留编辑状态）。 */
  dockHidden?: boolean;
  /** 放大为弹窗。 */
  onExpand?: () => void;
  /** P2-1：返回资料对象树。 */
  onBackToTree?: () => void;
}

/** Split comma/whitespace separated ref text into clean bible entry ids. */
export function parseRefs(text: string): string[] {
  return text.split(/[,，\s]+/).map((item) => item.trim()).filter(Boolean);
}

/** 只承载已生成的大纲与章卡编辑；大纲/细纲的 AI 生成统一放在创意模块。 */
export function OutlinePanel({
  open, onClose, project, api, chapters, readOnly = false,
  docked = false, dockHidden = false, onExpand, onBackToTree,
}: OutlinePanelProps) {
  const [tab, setTab] = useState<"outline" | "cards">("outline");
  const [outline, setOutline] = useState<OutlineDocument>({ volumes: [] });
  const [cards, setCards] = useState<ChapterCard[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [nextOutline, nextCards] = await Promise.all([
        api.getOutline(project.projectId),
        api.listCards(project.projectId),
      ]);
      setOutline(nextOutline);
      setCards(nextCards);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "大纲读取失败。");
    } finally {
      setLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => { if (open) void reload(); }, [open, reload]);

  const saveOutline = async () => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    try {
      await api.updateOutline(project.projectId, outline);
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "大纲保存失败。");
    } finally {
      setBusy(false);
    }
  };

  if (!open) return null;

  const outlineBody = (
    <>
        <p className="modal-subtitle">这里展示已成稿的大纲与章卡，方便随时查阅、顺手做小幅修改；需要 AI 生成大纲或细纲，请打开「创意」。章卡里的人物/场景填写圣经条目 id（逗号分隔）。</p>
        <div className="outline-tabs" role="tablist">
          <button type="button" role="tab" aria-selected={tab === "outline"}
            className={tab === "outline" ? "is-active" : ""} onClick={() => setTab("outline")}>大纲</button>
          <button type="button" role="tab" aria-selected={tab === "cards"}
            className={tab === "cards" ? "is-active" : ""} onClick={() => setTab("cards")}>章卡</button>
        </div>
        {error && <p className="bible-error" role="alert">{error}</p>}
        {tab === "outline" && (
          <OutlineEditor outline={outline} onChange={setOutline} onSave={() => void saveOutline()}
            busy={busy || loading} readOnly={readOnly} />
        )}
        {tab === "cards" && (
          <CardEditor project={project} api={api} chapters={chapters} cards={cards}
            onChanged={reload} readOnly={readOnly} />
        )}
    </>
  );

  // P1-4：同一份内容与状态；docked 时停靠左栏，可「放大为弹窗」长编辑。
  if (docked && onExpand) {
    return (
      <PlanningDockShell label="大纲与章卡" title="大纲与章卡" panelClassName="outline-panel"
        hidden={dockHidden} onExpand={onExpand} onBack={onBackToTree} onClose={onClose}>
        {outlineBody}
      </PlanningDockShell>
    );
  }

  return (
    <ModalWindow label="大纲与章卡" title="大纲与章卡" panelClassName="outline-panel" onClose={onClose}>
      {outlineBody}
    </ModalWindow>
  );
}


interface OutlineEditorProps {
  outline: OutlineDocument;
  onChange: (next: OutlineDocument) => void;
  onSave: () => void;
  busy: boolean;
  readOnly: boolean;
}

export function OutlineEditor({ outline, onChange, onSave, busy, readOnly }: OutlineEditorProps) {
  return (
    <div className="outline-editor">
      {outline.volumes.map((volume, vi) => (
        <section key={vi} className="outline-volume">
          <div className="outline-volume-head">
            <input aria-label={`卷${vi + 1}标题`} value={volume.title} placeholder="卷标题"
              onChange={(e) => onChange({
                volumes: outline.volumes.map((v, i) => i === vi ? { ...v, title: e.target.value } : v),
              })} />
            <button type="button" className="link-button" onClick={() => onChange({
              volumes: outline.volumes.filter((_, i) => i !== vi),
            })}>删除卷</button>
          </div>
          <textarea aria-label={`卷${vi + 1}简介`} value={volume.summary} placeholder="卷简介（可选）"
            className="outline-summary" onChange={(e) => onChange({
              volumes: outline.volumes.map((v, i) => i === vi ? { ...v, summary: e.target.value } : v),
            })} />
          {volume.chapters.map((chapter, ci) => (
            <div key={ci} className="outline-chapter">
              <input aria-label={`卷${vi + 1}章${ci + 1}标题`} value={chapter.title} placeholder="章节标题"
                onChange={(e) => onChange({
                  volumes: outline.volumes.map((v, i) => i === vi ? {
                    ...v, chapters: v.chapters.map((c, j) => j === ci ? { ...c, title: e.target.value } : c),
                  } : v),
                })} />
              <textarea aria-label={`卷${vi + 1}章${ci + 1}纲要`} value={chapter.summary} placeholder="章节纲要（可选）"
                className="outline-summary" onChange={(e) => onChange({
                  volumes: outline.volumes.map((v, i) => i === vi ? {
                    ...v, chapters: v.chapters.map((c, j) => j === ci ? { ...c, summary: e.target.value } : c),
                  } : v),
                })} />
              <button type="button" className="link-button" onClick={() => onChange({
                volumes: outline.volumes.map((v, i) => i === vi ? {
                  ...v, chapters: v.chapters.filter((_, j) => j !== ci),
                } : v),
              })}>删除章节</button>
            </div>
          ))}
          <button type="button" className="secondary-button" onClick={() => onChange({
            volumes: outline.volumes.map((v, i) => i === vi ? {
              ...v, chapters: [...v.chapters, { title: `第${v.chapters.length + 1}章`, summary: "" }],
            } : v),
          })}>添加章节</button>
        </section>
      ))}
      {outline.volumes.length === 0 && <p className="bible-empty">还没有大纲，从「添加卷」开始规划。</p>}
      <div className="outline-actions">
        <button type="button" className="secondary-button" onClick={() => onChange({
          volumes: [...outline.volumes, { title: `卷${outline.volumes.length + 1}`, summary: "", chapters: [] }],
        })}>添加卷</button>
        <button type="button" className="primary-button" disabled={busy || readOnly} onClick={onSave}>保存大纲</button>
      </div>
    </div>
  );
}

interface CardEditorProps {
  project: Project;
  api: WorkbenchApi;
  chapters: ChapterMetadata[];
  cards: ChapterCard[];
  onChanged: () => Promise<void>;
  readOnly: boolean;
}

function CardEditor({ project, api, chapters, cards, onChanged, readOnly }: CardEditorProps) {
  const [chapterId, setChapterId] = useState("");
  const [form, setForm] = useState<ChapterCardInput>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const existing = cards.find((card) => card.chapterId === chapterId);

  useEffect(() => {
    setConfirmDelete(false);
    if (!chapterId) { setForm({}); return; }
    const card = cards.find((item) => item.chapterId === chapterId);
    setForm(card ? {
      goal: card.goal, pov: card.pov, characters: card.characters, location: card.location,
      dateInStory: card.dateInStory, emotion: card.emotion, conflict: card.conflict,
      status: card.status, summary: card.summary,
    } : {});
  }, [chapterId, cards]);

  const patch = (value: Partial<ChapterCardInput>) => setForm((current) => ({ ...current, ...value }));

  const save = async () => {
    if (!chapterId || readOnly) return;
    setBusy(true);
    setError("");
    try {
      await api.upsertCard(project.projectId, chapterId, form);
      await onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "章卡保存失败。");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteCard(project.projectId, chapterId, "确认删除");
      setConfirmDelete(false);
      await onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "章卡删除失败。");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card-editor">
      <select aria-label="选择章节" value={chapterId} onChange={(e) => setChapterId(e.target.value)}>
        <option value="">选择要编辑章卡的章节…</option>
        {chapters.map((chapter) => (
          <option key={chapter.id} value={chapter.id}>
            {chapter.volume} 第{chapter.order}章 {chapter.title}
          </option>
        ))}
      </select>
      {error && <p className="bible-error" role="alert">{error}</p>}
      {chapterId && (
        <div className="card-form">
          <CardField label="本章目标" value={form.goal ?? ""} onChange={(v) => patch({ goal: v })} />
          <CardField label="视角（POV）" value={form.pov ?? ""} onChange={(v) => patch({ pov: v })} />
          <CardField label="出场人物（条目 id）" value={(form.characters ?? []).join(", ")}
            onChange={(v) => patch({ characters: parseRefs(v) })} />
          <CardField label="场景（条目 id）" value={(form.location ?? []).join(", ")}
            onChange={(v) => patch({ location: parseRefs(v) })} />
          <CardField label="故事内日期" value={form.dateInStory ?? ""} onChange={(v) => patch({ dateInStory: v })} />
          <CardField label="情绪节奏" value={form.emotion ?? ""} onChange={(v) => patch({ emotion: v })} />
          <CardField label="核心冲突" value={form.conflict ?? ""} onChange={(v) => patch({ conflict: v })} />
          <label className="card-field"><span>状态</span>
            <select aria-label="章卡状态" value={form.status ?? "规划中"}
              onChange={(e) => patch({ status: e.target.value as ChapterCardStatus })}>
              {STATUS_OPTIONS.map((option) => <option key={option} value={option}>{option}</option>)}
            </select>
          </label>
          <CardField label="情节要点" value={form.summary ?? ""} textarea
            onChange={(v) => patch({ summary: v })} />
          <div className="outline-actions">
            <button type="button" className="primary-button" disabled={busy || readOnly} onClick={() => void save()}>保存章卡</button>
            {existing && (confirmDelete ? (
              <>
                <button type="button" className="danger-button" disabled={busy || readOnly} onClick={() => void remove()}>确认删除</button>
                <button type="button" className="link-button" onClick={() => setConfirmDelete(false)}>取消</button>
              </>
            ) : (
              <button type="button" className="link-button" disabled={readOnly} onClick={() => setConfirmDelete(true)}>删除章卡</button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function CardField({ label, value, onChange, textarea }: {
  label: string; value: string; onChange: (value: string) => void; textarea?: boolean;
}) {
  return (
    <label className="card-field"><span>{label}</span>
      {textarea
        ? <textarea aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} />
        : <input aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} />}
    </label>
  );
}
