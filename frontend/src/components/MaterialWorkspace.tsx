import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { MaterialRecord, MaterialView, Project, SearchResult } from "../types";

interface WorkspaceProps {
  project: Project;
  api: WorkbenchApi;
  readOnly: boolean;
}

/** Manage authoritative materials independently from the disposable search cache. */
export function MaterialWorkspace(props: WorkspaceProps) {
  return <div className="s1-split"><MaterialManager {...props} /><SearchBrowser {...props} /></div>;
}

function MaterialManager({ project, api, readOnly }: WorkspaceProps) {
  const [items, setItems] = useState<MaterialRecord[]>([]);
  const [selected, setSelected] = useState<MaterialView | null>(null);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const reload = useCallback(async () => {
    try { setItems(await api.listMaterials(project.projectId)); }
    catch (err) { setError(messageOf(err, "素材列表读取失败。")); }
  }, [api, project.projectId]);
  useEffect(() => { void reload(); }, [reload]);

  const select = async (id: string) => {
    try {
      const material = await api.getMaterial(project.projectId, id);
      setSelected(material); setTitle(material.title); setBody(material.body); setError("");
    } catch (err) { setError(messageOf(err, "素材读取失败。")); }
  };
  const save = async () => {
    if (readOnly) return;
    if (!title.trim()) { setError("请填写素材标题。"); return; }
    setBusy(true); setError("");
    try {
      const result = selected
        ? await api.updateMaterial(project.projectId, selected.id, { title, body }, selected.fileHash)
        : await api.createMaterial(project.projectId, { title, body, tags: [] });
      setSelected(result.material); setConfirming(false); await reload();
      if (!result.indexUpdated) setError("素材已保存；检索缓存待重建，不影响权威内容。");
    } catch (err) { setError(messageOf(err, "素材保存失败。")); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    if (!selected || readOnly) return;
    setBusy(true); setError("");
    try {
      const result = await api.deleteMaterial(project.projectId, selected.id, selected.fileHash);
      setSelected(null); setTitle(""); setBody(""); setConfirming(false); await reload();
      if (!result.indexUpdated) setError("素材已删除；检索缓存待重建，不影响权威删除结果。");
    } catch (err) { setError(messageOf(err, "素材删除失败。")); }
    finally { setBusy(false); }
  };
  return <section className="s1-section"><h4>素材资料</h4>
    <div className="s1-material-list">{items.map((item) => <button key={item.id} type="button"
      className={selected?.id === item.id ? "is-active" : ""} onClick={() => void select(item.id)}>{item.title}</button>)}
      {items.length === 0 && <p>暂无素材，可在右侧检索前先从下方创建。</p>}</div>
    <input aria-label="素材标题" placeholder="素材标题" value={title} onChange={(e) => setTitle(e.target.value)} />
    <textarea aria-label="素材正文" placeholder="以纯文本保存资料，不执行 Markdown 或脚本" value={body}
      onChange={(e) => setBody(e.target.value)} />
    {error && <p className="bible-error" role="alert">{error}</p>}
    <div className="s1-actions"><button type="button" className="secondary-button" onClick={() => {
      setSelected(null); setTitle(""); setBody(""); setError("");
    }}>新素材</button><button type="button" className="primary-button" disabled={busy || readOnly}
      onClick={() => void save()}>{selected ? "保存修改" : "创建素材"}</button>
      {selected && (confirming ? <button type="button" className="danger-button" disabled={busy}
        onClick={() => void remove()}>确认删除</button> : <button type="button" className="link-button"
        disabled={readOnly} onClick={() => setConfirming(true)}>删除</button>)}</div>
  </section>;
}

function SearchBrowser({ project, api, readOnly }: WorkspaceProps) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async () => {
    if (!query.trim()) { setResults([]); return; }
    setBusy(true); setMessage("");
    try { setResults(await api.search(project.projectId, query.trim())); }
    catch (err) { setMessage(messageOf(err, "检索失败，可尝试重建索引。")); }
    finally { setBusy(false); }
  };
  const rebuild = async () => {
    setBusy(true);
    try {
      const status = await api.rebuildSearchIndex(project.projectId);
      setMessage(`索引已重建，共 ${status.documentCount} 份文档。`);
      if (query.trim()) setResults(await api.search(project.projectId, query.trim()));
    } catch (err) { setMessage(messageOf(err, "索引重建失败。")); }
    finally { setBusy(false); }
  };
  return <section className="s1-section"><h4>全文检索</h4><p className="s1-hint">覆盖已保存章节、素材和设定；SQLite 仅作可重建缓存。</p>
    <div className="s1-search-box"><input aria-label="检索关键词" placeholder="人物、地点、事件或资料关键词"
      value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void run(); }} />
      <button type="button" className="primary-button" disabled={busy} onClick={() => void run()}>检索</button></div>
    <button type="button" className="link-button" disabled={busy || readOnly} onClick={() => void rebuild()}>重建检索索引</button>
    {message && <p className="s1-hint" role="status">{message}</p>}
    <ul className="s1-result-list">{results.map((item) => <li key={`${item.kind}:${item.resourceId}`}>
      <strong>{item.title}</strong><span>{kindLabel(item.kind)}{item.volume && ` · ${item.volume}`}</span><p>{item.snippet}</p></li>)}
      {!busy && results.length === 0 && <li className="s1-empty">输入关键词后开始检索。</li>}</ul>
  </section>;
}

function kindLabel(kind: SearchResult["kind"]): string {
  return { chapter: "章节", material: "素材", setting: "设定" }[kind];
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}
