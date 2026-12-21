import { useCallback, useEffect, useState, type FormEvent } from "react";
import type { WorkbenchApi } from "../api/client";
import type {
  Project, ProjectSummary, SeriesSharedEntryType, SeriesView,
} from "../types";
import { ModalWindow } from "./ModalWindow";

const ENTRY_TYPES: { value: SeriesSharedEntryType; label: string }[] = [
  { value: "worldview", label: "世界观" },
  { value: "rule", label: "规则 / 体系" },
  { value: "timeline", label: "时间线" },
  { value: "relationship", label: "人物关系" },
];

function messageOf(caught: unknown, fallback: string): string {
  if (caught instanceof Error && caught.message) return caught.message;
  return fallback;
}

interface SeriesDialogProps {
  api: WorkbenchApi;
  projects: ProjectSummary[];
  currentProject: Project | null;
  onClose: () => void;
  onProjectUpdated?: (summary: ProjectSummary) => void;
  onRefreshProjects?: () => void | Promise<void>;
}

/** P2-19: multi-book series + shared worldview entries synced into a work's bible. */
export function SeriesDialog({
  api, projects, currentProject, onClose, onProjectUpdated, onRefreshProjects,
}: SeriesDialogProps) {
  const [series, setSeries] = useState<SeriesView[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [entryType, setEntryType] = useState<SeriesSharedEntryType>("worldview");
  const [entryName, setEntryName] = useState("");
  const [entryBody, setEntryBody] = useState("");
  const [memberProjectId, setMemberProjectId] = useState("");
  const [deleteArmed, setDeleteArmed] = useState(false);

  const load = useCallback(async (preferId?: string | null) => {
    setLoading(true);
    try {
      const rows = await api.listSeries();
      setSeries(rows);
      setSelectedId((current) => {
        const wanted = preferId ?? current;
        return wanted && rows.some((item) => item.id === wanted) ? wanted : rows[0]?.id ?? null;
      });
    } catch (err) {
      setError(messageOf(err, "系列列表读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const selected = series.find((item) => item.id === selectedId) ?? null;

  const replaceSeries = (view: SeriesView) => {
    setSeries((rows) => rows.map((item) => item.id === view.id ? view : item));
  };

  const createSeries = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || !newName.trim()) return;
    setBusy("create"); setError(""); setNotice("");
    try {
      const created = await api.createSeries({ name: newName.trim(), description: newDesc.trim() });
      setSeries((rows) => [created, ...rows]);
      setSelectedId(created.id);
      setNewName(""); setNewDesc("");
      setNotice(`已创建系列「${created.name}」，可把多部作品加入同一系列并维护共享世界观。`);
    } catch (err) {
      setError(messageOf(err, "创建系列失败，请稍后重试。"));
    } finally {
      setBusy("");
    }
  };

  const addMember = async () => {
    if (!selected || busy || !memberProjectId) return;
    setBusy("member"); setError(""); setNotice("");
    try {
      const updated = await api.updateProjectMetadata(memberProjectId, { seriesId: selected.id });
      onProjectUpdated?.(updated);
      await load(selected.id);
      setMemberProjectId("");
      setNotice(`已把「${updated.name}」加入系列「${selected.name}」。`);
    } catch (err) {
      setError(messageOf(err, "作品加入系列失败。"));
    } finally {
      setBusy("");
    }
  };

  const removeMember = async (projectId: string, name: string) => {
    if (!selected || busy) return;
    setBusy(`remove:${projectId}`); setError(""); setNotice("");
    try {
      const updated = await api.updateProjectMetadata(projectId, { seriesId: null });
      onProjectUpdated?.(updated);
      await load(selected.id);
      setNotice(`已将「${name}」移出系列（作品文件不受影响）。`);
    } catch (err) {
      setError(messageOf(err, "移出系列失败。"));
    } finally {
      setBusy("");
    }
  };

  const addEntry = async (event: FormEvent) => {
    event.preventDefault();
    if (!selected || busy || !entryName.trim()) return;
    setBusy("entry"); setError(""); setNotice("");
    try {
      const view = await api.addSeriesSharedEntry(selected.id, {
        type: entryType,
        name: entryName.trim(),
        body: entryBody.trim(),
      });
      replaceSeries(view);
      setEntryName(""); setEntryBody("");
      setNotice(`已添加共享设定「${entryName.trim()}」，同步后会写入成员作品的设定库。`);
    } catch (err) {
      setError(messageOf(err, "添加共享设定失败。"));
    } finally {
      setBusy("");
    }
  };

  const removeEntry = async (entryId: string, name: string) => {
    if (!selected || busy) return;
    setBusy(`entry:${entryId}`); setError(""); setNotice("");
    try {
      const view = await api.deleteSeriesSharedEntry(selected.id, entryId);
      replaceSeries(view);
      setNotice(`已从系列移除共享设定「${name}」（已同步到作品里的条目不会被删除）。`);
    } catch (err) {
      setError(messageOf(err, "移除共享设定失败。"));
    } finally {
      setBusy("");
    }
  };

  const syncToCurrent = async () => {
    if (!currentProject || !selected || busy) return;
    setBusy("sync"); setError(""); setNotice("");
    try {
      const result = await api.syncSeriesToProject(currentProject.projectId);
      setNotice(result.entriesCreated.length > 0
        ? `已同步 ${result.entriesCreated.length} 条共享设定到当前作品：${result.entriesCreated.join("、")}。`
        : result.note);
    } catch (err) {
      setError(messageOf(err, "同步共享世界观失败。"));
    } finally {
      setBusy("");
    }
  };

  const deleteSeries = async () => {
    if (!selected || busy) return;
    setBusy("delete"); setError(""); setNotice("");
    try {
      const name = selected.name;
      await api.deleteSeries(selected.id);
      setDeleteArmed(false);
      await onRefreshProjects?.();
      await load(null);
      setNotice(`已删除系列「${name}」；原成员作品保留，仅解除系列归属。`);
    } catch (err) {
      setError(messageOf(err, "删除系列失败。"));
    } finally {
      setBusy("");
    }
  };

  const currentIsMember = !!currentProject && !!selected
    && selected.members.some((member) => member.projectId === currentProject.projectId);
  const candidates = selected
    ? projects.filter((item) => item.seriesId !== selected.id)
    : [];

  return (
    <ModalWindow label="系列与共享世界观" title="系列与共享世界观" panelClassName="series-dialog"
      onClose={onClose}>
      <div className="series-body">
        {error && <p role="alert" className="form-error">{error}</p>}
        {notice && <p role="status" className="library-status">{notice}</p>}
        {loading ? <p className="s1-hint">正在读取系列…</p> : (
          <div className="series-layout">
            <aside className="series-list" aria-label="系列列表">
              <form className="series-create" onSubmit={(event) => void createSeries(event)}>
                <strong>新建系列</strong>
                <input className="text-field" value={newName} maxLength={120}
                  aria-label="系列名称" placeholder="例如：雾港三部曲"
                  onChange={(event) => setNewName(event.target.value)} />
                <input className="text-field" value={newDesc} maxLength={1000}
                  aria-label="系列简介" placeholder="系列简介（可选）"
                  onChange={(event) => setNewDesc(event.target.value)} />
                <button type="submit" className="primary-button" disabled={!!busy || !newName.trim()}>
                  {busy === "create" ? "创建中…" : "创建系列"}
                </button>
              </form>
              {series.length === 0 ? <p className="s1-hint">还没有系列，先创建一个系列来关联多部作品。</p> : (
                <ul className="series-items">
                  {series.map((item) => (
                    <li key={item.id}>
                      <button type="button" className={item.id === selectedId ? "is-active" : ""}
                        onClick={() => { setSelectedId(item.id); setDeleteArmed(false); setNotice(""); }}>
                        <strong>{item.name}</strong>
                        <span>{item.members.length} 部作品 · {item.sharedEntries.length} 条共享设定</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </aside>

            {selected && (
              <section className="series-detail" aria-label="系列详情">
                <header className="series-detail-head">
                  <div>
                    <h3>{selected.name}</h3>
                    {selected.description && <p className="s1-hint">{selected.description}</p>}
                  </div>
                  {deleteArmed ? (
                    <div className="analysis-detail-actions">
                      <button type="button" className="secondary-button"
                        onClick={() => setDeleteArmed(false)}>取消</button>
                      <button type="button" className="danger-button" disabled={!!busy}
                        onClick={() => void deleteSeries()}>
                        {busy === "delete" ? "删除中…" : "确认删除系列"}
                      </button>
                    </div>
                  ) : (
                    <button type="button" className="secondary-button" disabled={!!busy}
                      onClick={() => setDeleteArmed(true)}>删除系列</button>
                  )}
                </header>

                <div className="series-section">
                  <h4>成员作品</h4>
                  {selected.members.length === 0 ? <p className="s1-hint">还没有作品加入此系列。</p> : (
                    <ul className="series-members">
                      {selected.members.map((member) => (
                        <li key={member.projectId}>
                          <span>{member.name}</span>
                          <button type="button" className="secondary-button"
                            disabled={!!busy}
                            onClick={() => void removeMember(member.projectId, member.name)}>
                            移出系列
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                  <div className="analysis-instruction-row">
                    <label>把作品加入本系列
                      <select value={memberProjectId} aria-label="选择要加入系列的作品"
                        onChange={(event) => setMemberProjectId(event.target.value)}>
                        <option value="">选择作品…</option>
                        {candidates.map((item) => (
                          <option key={item.projectId} value={item.projectId}>{item.name}</option>
                        ))}
                      </select>
                    </label>
                    <button type="button" className="secondary-button"
                      disabled={!!busy || !memberProjectId} onClick={() => void addMember()}>
                      加入系列
                    </button>
                  </div>
                </div>

                <div className="series-section">
                  <h4>共享世界观</h4>
                  <p className="s1-hint">共享条目只存放在本机系列里；点击同步后写入当前作品的设定库，重复同步自动去重。</p>
                  {selected.sharedEntries.length === 0 ? <p className="s1-hint">还没有共享设定。</p> : (
                    <ul className="series-entries">
                      {selected.sharedEntries.map((entry) => (
                        <li key={entry.id}>
                          <div>
                            <strong>{entry.name}</strong>
                            <em>{ENTRY_TYPES.find((item) => item.value === entry.type)?.label ?? entry.type}</em>
                            {entry.body && <p>{entry.body}</p>}
                          </div>
                          <button type="button" className="secondary-button" disabled={!!busy}
                            onClick={() => void removeEntry(entry.id, entry.name)}>移除</button>
                        </li>
                      ))}
                    </ul>
                  )}
                  <form className="series-entry-form" onSubmit={(event) => void addEntry(event)}>
                    <label>类型
                      <select value={entryType} aria-label="共享设定类型"
                        onChange={(event) => setEntryType(event.target.value as SeriesSharedEntryType)}>
                        {ENTRY_TYPES.map((item) => (
                          <option key={item.value} value={item.value}>{item.label}</option>
                        ))}
                      </select>
                    </label>
                    <label>名称
                      <input className="text-field" value={entryName} maxLength={200}
                        aria-label="共享设定名称"
                        onChange={(event) => setEntryName(event.target.value)} />
                    </label>
                    <label>内容
                      <textarea className="text-field" value={entryBody} maxLength={8000} rows={3}
                        aria-label="共享设定内容"
                        onChange={(event) => setEntryBody(event.target.value)} />
                    </label>
                    <button type="submit" className="secondary-button"
                      disabled={!!busy || !entryName.trim()}>
                      {busy === "entry" ? "添加中…" : "添加共享设定"}
                    </button>
                  </form>
                  <div className="s1-actions">
                    <button type="button" className="primary-button"
                      disabled={!!busy || !currentIsMember}
                      title={!currentProject ? "请先打开一部作品" : !currentIsMember ? "当前作品尚未加入此系列" : ""}
                      onClick={() => void syncToCurrent()}>
                      {busy === "sync" ? "同步中…" : "同步共享设定到当前作品"}
                    </button>
                    {currentProject && !currentIsMember && (
                      <span className="s1-hint">当前作品尚未加入此系列，加入并选择当前作品后再同步。</span>
                    )}
                  </div>
                </div>
              </section>
            )}
          </div>
        )}
      </div>
    </ModalWindow>
  );
}