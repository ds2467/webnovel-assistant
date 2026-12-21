import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  BibleDocumentResponse,
  ColdStartPick,
  DerivativeInfo,
  HealthReport,
  NameCandidate,
  Project,
  SettingEntry,
  SettingEntryType,
} from "../types";
import { ModalWindow } from "./ModalWindow";
import { RelationshipGraph, type RelationshipDraft } from "./RelationshipGraph";
import { UndoToast } from "./UndoToast";

const TYPE_LABELS: Record<SettingEntryType, string> = {
  worldview: "世界观",
  storyline: "故事线",
  ending: "结局",
  character: "人物",
  relationship: "关系",
  timeline: "时间线",
  rule: "铁律",
};

const TYPE_ORDER: SettingEntryType[] = [
  "worldview", "storyline", "ending", "character", "relationship", "timeline", "rule",
];

const CATEGORY_LABELS: Record<NameCandidate["category"], string> = {
  character: "人名",
  place: "地名",
  faction: "势力",
  skill: "功法",
};

export type BibleView = "all" | "characters" | "glossary" | SettingEntryType;

const VIEW_TITLES: Record<BibleView, string> = {
  all: "作品设定",
  characters: "角色库",
  glossary: "词条库",
  ...TYPE_LABELS,
};

const VIEW_LABELS: Record<BibleView, string> = {
  ...VIEW_TITLES,
  characters: "角色库",
  glossary: "词条库",
};

interface BiblePanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  readOnly?: boolean;
  initialView?: BibleView;
}

/** Modal exposing the bible single-source setting domain (minimal editor for S1). */
export function BiblePanel({ open, onClose, project, api, readOnly = false, initialView = "all" }: BiblePanelProps) {
  const [view, setView] = useState<BibleView>(initialView);
  const [bible, setBible] = useState<BibleDocumentResponse | null>(null);
  const [derivatives, setDerivatives] = useState<DerivativeInfo[]>([]);
  const [health, setHealth] = useState<HealthReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [formType, setFormType] = useState<SettingEntryType>("worldview");
  const [formName, setFormName] = useState("");
  const [formBody, setFormBody] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  // P1-13: edit an existing entry in place and keep one short-lived undo slot.
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editType, setEditType] = useState<SettingEntryType>("worldview");
  const [editName, setEditName] = useState("");
  const [editAliases, setEditAliases] = useState("");
  const [editBody, setEditBody] = useState("");
  const [undo, setUndo] = useState<{ message: string; run: () => Promise<void> } | null>(null);
  const [undoBusy, setUndoBusy] = useState(false);
  const [repairBusy, setRepairBusy] = useState(false);
  const [repairNotice, setRepairNotice] = useState("");

  // Cold-start wizard state: suggestions are read-only until explicitly adopted.
  const [coldOpen, setColdOpen] = useState(false);
  const [candidates, setCandidates] = useState<NameCandidate[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [types, setTypes] = useState<Record<string, SettingEntryType>>({});
  const [coldInfo, setColdInfo] = useState("");
  const [coldNotice, setColdNotice] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [nextBible, nextDerivatives, nextHealth] = await Promise.all([
        api.getBible(project.projectId),
        api.getDerivatives(project.projectId),
        api.getHealth(project.projectId),
      ]);
      setBible(nextBible);
      setDerivatives(nextDerivatives);
      setHealth(nextHealth);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "设定读取失败。");
    } finally {
      setLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (open) void reload();
  }, [open, reload]);

  useEffect(() => {
    if (!open) return;
    setEditingId(null);
    setUndo(null);
    setView(initialView);
    if (initialView === "characters") {
      setFormType("character");
    } else if (initialView !== "all" && initialView !== "glossary") {
      setFormType(initialView as SettingEntryType);
    } else if (initialView === "glossary") {
      setFormType((current) => (current === "character" ? "worldview" : current));
    }
  }, [open, initialView]);

  const repairPaths = async () => {
    if (readOnly) return;
    setRepairBusy(true);
    setRepairNotice("");
    setError("");
    try {
      const result = await api.repairChapterPaths(project.projectId);
      setRepairNotice(result.repaired > 0
        ? `已修复 ${result.repaired} 个章节路径。`
        : "没有需要修复的章节路径。");
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "章节路径修复失败。");
    } finally {
      setRepairBusy(false);
    }
  };

  const createEntry = async () => {
    if (readOnly) return;
    const name = formName.trim();
    if (!name) { setError("请填写条目名称。"); return; }
    setBusy(true);
    setError("");
    try {
      const createType: SettingEntryType = view === "characters"
        ? "character"
        : view === "glossary"
          ? (formType === "character" ? "worldview" : formType)
          : view !== "all"
            ? view
            : formType;
      await api.createBibleEntry(project.projectId, {
        type: createType, name, body: formBody,
      });
      setFormName("");
      setFormBody("");
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "条目创建失败。");
    } finally {
      setBusy(false);
    }
  };

  const createRelation = async (draft: RelationshipDraft): Promise<boolean> => {
    if (readOnly) return false;
    setBusy(true);
    setError("");
    try {
      await api.createBibleEntry(project.projectId, {
        type: "relationship", name: draft.name, body: draft.body, refs: draft.refs,
      });
      await reload();
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "人物关系创建失败。");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const deleteEntry = async (entryId: string) => {
    if (readOnly) return;
    const removed = bible?.entries.find((item) => item.id === entryId) ?? null;
    setBusy(true);
    setError("");
    try {
      await api.deleteBibleEntry(project.projectId, entryId, "确认删除");
      setConfirmDeleteId(null);
      if (editingId === entryId) setEditingId(null);
      if (removed) {
        setUndo({
          message: `已删除设定「${removed.name}」`,
          run: async () => {
            await api.createBibleEntry(project.projectId, {
              type: removed.type, name: removed.name, aliases: removed.aliases,
              fields: removed.fields, refs: removed.refs, body: removed.body,
            });
            await reload();
          },
        });
      }
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "条目删除失败。");
    } finally {
      setBusy(false);
    }
  };

  const startEdit = (entry: SettingEntry) => {
    setConfirmDeleteId(null);
    setEditingId(entry.id);
    setEditType(entry.type);
    setEditName(entry.name);
    setEditAliases(entry.aliases.join("、"));
    setEditBody(entry.body);
  };

  const saveEdit = async (entry: SettingEntry) => {
    if (readOnly) return;
    const name = editName.trim();
    if (!name) { setError("请填写条目名称。"); return; }
    const previous: SettingEntry = { ...entry };
    setBusy(true);
    setError("");
    try {
      await api.updateBibleEntry(project.projectId, entry.id, {
        type: editType, name,
        aliases: editAliases.split(/[，,、\n]/).map((item) => item.trim()).filter(Boolean),
        body: editBody,
      });
      setEditingId(null);
      setUndo({
        message: `已修改设定「${name}」`,
        run: async () => {
          await api.updateBibleEntry(project.projectId, entry.id, {
            type: previous.type, name: previous.name, aliases: previous.aliases,
            fields: previous.fields, refs: previous.refs, body: previous.body,
          });
          await reload();
        },
      });
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "条目修改失败。");
    } finally {
      setBusy(false);
    }
  };

  const runUndo = async () => {
    if (!undo || undoBusy || readOnly) return;
    setUndoBusy(true);
    setError("");
    try {
      await undo.run();
      setUndo(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "撤销失败，请稍后重试。");
    } finally {
      setUndoBusy(false);
    }
  };

  const regenerate = async () => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    try {
      await api.regenerateDerivatives(project.projectId);
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "派生物重建失败。");
    } finally {
      setBusy(false);
    }
  };

  const runScan = async () => {
    setBusy(true);
    setError("");
    setColdNotice("");
    try {
      const result = await api.scanColdStart(project.projectId);
      setCandidates(result.candidates);
      setSelected(new Set(result.candidates.map((item) => item.key)));
      setTypes(Object.fromEntries(result.candidates.map((item) => [item.key, item.type])));
      setColdInfo(
        `扫描 ${result.chaptersScanned} 章 / ${result.wordsScanned.toLocaleString("zh-CN")} 字，` +
        `发现 ${result.candidates.length} 个候选（已忽略 ${result.ignoredCount} 个）。`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "冷启动扫描失败。");
    } finally {
      setBusy(false);
    }
  };

  const toggleCandidate = (key: string) => {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  };

  const applyDecisions = async (mode: "adopt" | "ignore") => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    setColdNotice("");
    let notice = "";
    try {
      if (mode === "adopt") {
        const adopt: ColdStartPick[] = candidates
          .filter((item) => selected.has(item.key))
          .map((item) => ({ key: item.key, name: item.name, type: types[item.key] ?? item.type }));
        if (adopt.length === 0) { setError("请先勾选要入库的候选。"); setBusy(false); return; }
        const result = await api.applyColdStart(project.projectId, { adopt, ignore: [] });
        notice = `已入库 ${result.adopted.length} 条${result.skipped.length ? `，跳过 ${result.skipped.length} 条重复` : ""}。`;
      } else {
        const ignore = candidates.filter((item) => selected.has(item.key)).map((item) => item.name);
        if (ignore.length === 0) { setError("请先勾选要忽略的候选。"); setBusy(false); return; }
        const result = await api.applyColdStart(project.projectId, { adopt: [], ignore });
        notice = `已忽略 ${result.ignored.length} 个候选。`;
      }
      await reload();
      await runScan();
      // runScan clears the notice to prep a fresh scan; restore the decision result.
      setColdNotice(notice);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "冷启动提交失败。");
    } finally {
      setBusy(false);
    }
  };

  if (!open) return null;
  const allEntries = bible?.entries ?? [];
  const entries = allEntries.filter((entry) => {
    if (view === "all") return true;
    if (view === "characters") return entry.type === "character";
    if (view === "glossary") return entry.type !== "character";
    return entry.type === view;
  });
  const availableTypes = TYPE_ORDER.filter((type) => {
    if (view === "all") return true;
    if (view === "characters") return type === "character";
    if (view === "glossary") return type !== "character";
    return type === view;
  });
  const currentFormType = availableTypes.includes(formType) ? formType : availableTypes[0] ?? "worldview";
  const staleCount = derivatives.filter((item) => item.stale).length;
  const title = VIEW_TITLES[view];
  const description = view === "characters"
    ? "角色库来自圣经.md 的人物条目，AI 生成时会参考角色设定与别名，避免人物跑偏。"
    : view === "glossary"
      ? "词条库汇总世界观、故事线、关系、时间线、铁律等非人物条目，AI 生成时会参考这些设定。"
      : view === "all"
        ? "圣经.md 是设定唯一事实源；派生物由系统同事务生成，只读。"
        : `当前只查看「${VIEW_LABELS[view]}」类设定，仍保存在圣经.md 单一事实源中。`;

  return (
    <ModalWindow label={title} title={title} panelClassName="bible-panel" onClose={onClose}>
        <p className="modal-subtitle">{description}</p>

        {health && health.issues.length > 0 && (
          <div className="bible-health-wrap">
            <ul className="bible-health" aria-label="体检问题">
              {health.issues.map((issue, index) => (
                <li key={index} className={issue.severity === "error" ? "health-error" : "health-warning"}>
                  <strong>{issue.severity === "error" ? "错误" : "警告"}</strong> {issue.message}
                </li>
              ))}
            </ul>
            {health.issues.some((issue) => issue.code === "CHAPTER_PATH_MISMATCH") && (
              <div className="s1-actions">
                <button type="button" className="secondary-button" disabled={repairBusy || readOnly}
                  onClick={() => void repairPaths()}>
                  {repairBusy ? "修复中…" : "修复章节路径"}
                </button>
              </div>
            )}
          </div>
        )}
        {repairNotice && <p className="s1-hint" role="status">{repairNotice}</p>}

        <section className="cold-start" aria-label="冷启动向导">
          <button type="button" className="secondary-button cold-start-toggle"
            aria-expanded={coldOpen} onClick={() => setColdOpen((value) => !value)}>
            {coldOpen ? "收起冷启动" : "从正文扫描设定（冷启动）"}
          </button>
          {coldOpen && <>
            <p className="cold-start-hint">扫描已保存章节，按词频与规则推测人名 / 地名 / 势力 / 功法。只生成候选，采纳才写入圣经，可随时忽略。</p>
            <button type="button" className="primary-button" disabled={busy || loading}
              onClick={() => void runScan()}>{busy ? "扫描中…" : "扫描已保存章节"}</button>
            {coldInfo && <p className="cold-start-info" role="status">{coldInfo}</p>}
            {candidates.length > 0 && <>
              <div className="cold-start-actions">
                <button type="button" className="primary-button" disabled={busy || readOnly || selected.size === 0}
                  onClick={() => void applyDecisions("adopt")}>采纳勾选（{selected.size}）</button>
                <button type="button" className="secondary-button" disabled={busy || readOnly || selected.size === 0}
                  onClick={() => void applyDecisions("ignore")}>忽略勾选（{selected.size}）</button>
              </div>
              <ul className="cold-start-list">
                {candidates.map((item) => (
                  <li key={item.key} className="cold-start-item">
                    <label className="cold-start-pick">
                      <input type="checkbox" checked={selected.has(item.key)}
                        aria-label={`选择候选 ${item.name}`}
                        onChange={() => toggleCandidate(item.key)} />
                      <strong>{item.name}</strong>
                      <span className="cold-start-cat">{CATEGORY_LABELS[item.category]}</span>
                      <span className="cold-start-count">{item.count} 次</span>
                    </label>
                    <select aria-label={`${item.name} 的条目类型`} value={types[item.key] ?? item.type}
                      onChange={(event) => setTypes((current) => ({ ...current, [item.key]: event.target.value as SettingEntryType }))}>
                      {TYPE_ORDER.map((value) => <option key={value} value={value}>{TYPE_LABELS[value]}</option>)}
                    </select>
                    {item.samples[0] && <p className="cold-start-sample">{item.samples[0]}</p>}
                  </li>
                ))}
              </ul>
            </>}
            {coldNotice && <p className="cold-start-notice" role="status">{coldNotice}</p>}
          </>}
        </section>

        <div className="bible-create">
          <select aria-label="条目类型" value={currentFormType}
            onChange={(event) => setFormType(event.target.value as SettingEntryType)}>
            {availableTypes.map((value) => <option key={value} value={value}>{TYPE_LABELS[value]}</option>)}
          </select>
          <input aria-label="条目名称" placeholder="条目名称" value={formName}
            onChange={(event) => setFormName(event.target.value)} />
          <button type="button" className="primary-button" disabled={busy || loading || readOnly} onClick={() => void createEntry()}>
            新增条目
          </button>
        </div>
        <textarea aria-label="条目描述" placeholder="条目描述（可选）" value={formBody}
          onChange={(event) => setFormBody(event.target.value)} className="bible-body-input" />

        {error && <p className="bible-error" role="alert">{error}</p>}
        {undo && <UndoToast inline message={undo.message} busy={undoBusy}
          onUndo={() => void runUndo()} onDismiss={() => setUndo(null)} />}

        {(view === "all" || view === "characters" || view === "relationship") && (
          <RelationshipGraph entries={allEntries} readOnly={readOnly} busy={busy || loading}
            onCreateRelation={createRelation} />
        )}

        <div className="bible-groups">
          {TYPE_ORDER.map((type) => {
            const group = entries.filter((entry) => entry.type === type);
            if (group.length === 0) return null;
            return (
              <section key={type} className="bible-group">
                <h4>{TYPE_LABELS[type]}{type === "character" ? "（角色库）" : ""}</h4>
                <ul>
                  {group.map((entry) => (
                    <li key={entry.id} className="bible-entry">
                      {editingId === entry.id ? (
                        <form className="bible-edit-form" onSubmit={(event) => {
                          event.preventDefault();
                          void saveEdit(entry);
                        }}>
                          <div className="bible-edit-row">
                            <select aria-label="编辑条目类型" value={editType}
                              onChange={(event) => setEditType(event.target.value as SettingEntryType)}>
                              {TYPE_ORDER.map((value) => <option key={value} value={value}>{TYPE_LABELS[value]}</option>)}
                            </select>
                            <input aria-label="编辑条目名称" value={editName} maxLength={200}
                              onChange={(event) => setEditName(event.target.value)} />
                          </div>
                          <input aria-label="编辑条目别名" placeholder="别名（用顿号或逗号分隔）"
                            value={editAliases} onChange={(event) => setEditAliases(event.target.value)} />
                          <textarea aria-label="编辑条目描述" placeholder="条目描述"
                            value={editBody} onChange={(event) => setEditBody(event.target.value)} />
                          <div className="flex gap-2">
                            <button type="submit" className="primary-button" disabled={busy || loading || readOnly}>保存修改</button>
                            <button type="button" className="secondary-button" onClick={() => setEditingId(null)}>取消</button>
                          </div>
                        </form>
                      ) : <>
                        <div className="bible-entry-head">
                          <strong>{entry.name}</strong>
                          <span className="bible-entry-actions">
                            <button type="button" className="link-button" disabled={readOnly || busy}
                              onClick={() => startEdit(entry)}>编辑</button>
                            {confirmDeleteId === entry.id ? (
                              <span className="bible-delete-confirm">
                                <button type="button" className="danger-button" disabled={busy || readOnly}
                                  onClick={() => void deleteEntry(entry.id)}>确认删除</button>
                                <button type="button" onClick={() => setConfirmDeleteId(null)}>取消</button>
                              </span>
                            ) : (
                              <button type="button" className="link-button" disabled={readOnly}
                                onClick={() => setConfirmDeleteId(entry.id)}>删除</button>
                            )}
                          </span>
                        </div>
                        {entry.aliases.length > 0 && <p className="bible-aliases">别名：{entry.aliases.join("、")}</p>}
                        {entry.body && <p className="bible-entry-body">{entry.body}</p>}
                      </>}
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
          {!loading && entries.length === 0 && (
            <p className="bible-empty">
              {view === "characters"
                ? "角色库还没有角色，从上方新增第一条角色设定开始。"
                : view === "glossary"
                  ? "词条库还没有词条，从上方新增第一条世界观/地点/规则等设定开始。"
                  : "还没有设定条目，从上方新增第一条开始，或用冷启动扫描正文。"}
            </p>
          )}
        </div>

        <div className="bible-derivatives">
          <h4>派生物（只读）{staleCount > 0 && <span className="bible-stale-badge">{staleCount} 个过期</span>}</h4>
          <ul>
            {derivatives.map((item) => (
              <li key={item.path} className={item.stale ? "derivative-stale" : "derivative-fresh"}>
                <span>{item.path}</span>
                <span>{item.stale ? "已过期（被外部修改）" : "已同步"}</span>
              </li>
            ))}
          </ul>
          {staleCount > 0 && (
            <button type="button" className="primary-button" disabled={busy || readOnly} onClick={() => void regenerate()}>
              重新生成派生物
            </button>
          )}
        </div>
    </ModalWindow>
  );
}

export { TYPE_LABELS };
export type { SettingEntry };
