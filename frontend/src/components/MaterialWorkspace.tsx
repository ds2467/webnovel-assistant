import { useCallback, useEffect, useMemo, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  MaterialRecord, MaterialView, Project, SearchResult, VolumeInfo,
} from "../types";
import { messageOf } from "../lib/errors";

interface WorkspaceProps {
  project: Project;
  api: WorkbenchApi;
  readOnly: boolean;
  volumes?: VolumeInfo[];
  /** 点击检索结果定位到章节 / 设定；keyword 为本次实际检索词。 */
  onLocate?: (result: SearchResult, keyword: string) => void;
}

type KindFilter = "all" | SearchResult["kind"];

/**
 * 右栏助手槽的查询区。
 * 检索常驻在上（写作时高频，随时可查），素材录入折叠在下（低频，不占版面）。
 */
export function MaterialWorkspace(props: WorkspaceProps) {
  return <div className="rail-query"><SearchBrowser {...props} /><MaterialDrawer {...props} /></div>;
}

export function splitHighlightParts(snippet: string, terms: string[]): { text: string; match: boolean }[] {
  const cleaned = [...new Set(terms.map((term) => term.trim()).filter(Boolean))]
    .sort((left, right) => right.length - left.length);
  if (cleaned.length === 0) return snippet ? [{ text: snippet, match: false }] : [];
  const escaped = cleaned.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pattern = new RegExp(escaped.join("|"), "gi");
  const parts: { text: string; match: boolean }[] = [];
  let cursor = 0;
  for (const found of snippet.matchAll(pattern)) {
    const start = found.index ?? 0;
    if (start > cursor) parts.push({ text: snippet.slice(cursor, start), match: false });
    parts.push({ text: found[0], match: true });
    cursor = start + found[0].length;
  }
  if (cursor < snippet.length) parts.push({ text: snippet.slice(cursor), match: false });
  return parts;
}

function SearchBrowser({ project, api, readOnly, volumes = [], onLocate }: WorkspaceProps) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [searched, setSearched] = useState(false);
  const [searchedKeyword, setSearchedKeyword] = useState("");
  const [kind, setKind] = useState<KindFilter>("all");
  const [semantic, setSemantic] = useState(false);
  const [volume, setVolume] = useState("");
  const [role, setRole] = useState("");
  const [characters, setCharacters] = useState<string[]>([]);

  useEffect(() => {
    if (typeof api.getBible !== "function") return;
    let active = true;
    api.getBible(project.projectId).then((bible) => {
      if (!active) return;
      const names = bible.entries
        .filter((entry) => entry.type === "character")
        .map((entry) => entry.name);
      setCharacters([...new Set(names)]);
    }).catch(() => {
      if (active) setCharacters([]);
    });
    return () => { active = false; };
  }, [api, project.projectId]);

  const run = async () => {
    const keyword = query.trim();
    if (!keyword && !role) { setResults([]); setSearched(false); setSearchedKeyword(""); return; }
    const actualQuery = role ? `${keyword} ${role}`.trim() : keyword;
    setBusy(true); setMessage("");
    try {
      const kindFilter = kind === "all" ? undefined : kind;
      const found = !semantic && kindFilter === undefined && !volume
        ? await api.search(project.projectId, actualQuery)
        : semantic
          ? await api.search(project.projectId, actualQuery, kindFilter, volume || undefined, true)
          : await api.search(project.projectId, actualQuery, kindFilter, volume || undefined);
      setResults(found);
      setSearched(true);
      setSearchedKeyword(actualQuery);
    } catch (err) {
      setMessage(messageOf(err, "检索失败，可尝试重建索引。"));
    } finally { setBusy(false); }
  };
  const rebuild = async () => {
    setBusy(true);
    try {
      const status = await api.rebuildSearchIndex(project.projectId);
      setMessage(`索引已重建，共 ${status.documentCount} 份文档。`);
      const keyword = query.trim();
      if (keyword || role) {
        const actualQuery = role ? `${keyword} ${role}`.trim() : keyword;
        const kindFilter = kind === "all" ? undefined : kind;
        const found = !semantic && kindFilter === undefined && !volume
          ? await api.search(project.projectId, actualQuery)
          : semantic
            ? await api.search(project.projectId, actualQuery, kindFilter, volume || undefined, true)
            : await api.search(project.projectId, actualQuery, kindFilter, volume || undefined);
        setResults(found); setSearched(true); setSearchedKeyword(actualQuery);
      }
    } catch (err) { setMessage(messageOf(err, "索引重建失败。")); }
    finally { setBusy(false); }
  };

  const highlightTerms = useMemo(
    () => searchedKeyword.split(/\s+/).filter(Boolean),
    [searchedKeyword],
  );

  return <section className="rail-search" aria-label="全文检索">
    <div className="rail-head"><span className="rail-kicker">检索全书</span>
      <button type="button" className="rail-link" disabled={busy || readOnly} title="覆盖已保存章节、素材与设定；SQLite 仅作可重建缓存"
        onClick={() => void rebuild()}>重建索引</button></div>
    <div className="rail-search-box">
      <input aria-label="检索关键词" placeholder="人物、地点、功法、资料" value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => { if (event.key === "Enter") void run(); }} />
      <button type="button" className="rail-go" aria-label="检索" disabled={busy || (!query.trim() && !role)}
        onClick={() => void run()}>{busy ? "…" : "查"}</button>
    </div>
    <div className="rail-search-filters" aria-label="检索筛选">
      <select aria-label="检索类型" value={kind}
        onChange={(event) => setKind(event.target.value as KindFilter)}>
        <option value="all">全部类型</option>
        <option value="chapter">章节</option>
        <option value="setting">设定</option>
        <option value="material">素材</option>
        <option value="summary">摘要</option>
        <option value="memory">记忆</option>
      </select>
      <select aria-label="筛选分卷" value={volume}
        onChange={(event) => setVolume(event.target.value)}>
        <option value="">全部分卷</option>
        {volumes.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
      </select>
      <select aria-label="筛选角色" value={role}
        onChange={(event) => setRole(event.target.value)}>
        <option value="">全部角色</option>
        {characters.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
      <label className="rail-search-semantic" title="同时检索摘要与已确认的记忆条目（关键词 + 本地向量混合排序）">
        <input type="checkbox" aria-label="混合召回" checked={semantic}
          onChange={(event) => setSemantic(event.target.checked)} />
        混合召回
      </label>
    </div>
    {message && <p className="rail-note" role="status">{message}</p>}
    <ul className="rail-results">
      {results.map((item) => {
        const content = <>
          <div className="rail-result-head"><strong>{item.title}</strong>
            <span>{kindLabel(item.kind)}{item.volume && ` · ${item.volume}`}</span></div>
          <p className="rail-result-snippet">
            {splitHighlightParts(item.snippet, highlightTerms).map((part, index) => (
              part.match ? <mark key={index}>{part.text}</mark> : <span key={index}>{part.text}</span>
            ))}
          </p>
        </>;
        return <li key={`${item.kind}:${item.resourceId}`}>
          {onLocate ? (
            <button type="button" className="rail-result-button"
              title={item.kind === "chapter" ? "跳转到该章节并定位关键词" : "打开设定目录"}
              onClick={() => onLocate(item, searchedKeyword)}>
              {content}
            </button>
          ) : content}
        </li>;
      })}
      {results.length === 0 && <li className="rail-empty">{searched ? "没有命中，换个更短的词试试。" : "输入关键词后开始检索。"}</li>}
    </ul>
  </section>;
}

function MaterialDrawer({ project, api, readOnly }: WorkspaceProps) {
  const [open, setOpen] = useState(false);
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

  const startNew = () => {
    setSelected(null); setTitle(""); setBody(""); setError(""); setConfirming(false); setOpen(true);
  };
  const select = async (id: string) => {
    try {
      const material = await api.getMaterial(project.projectId, id);
      setSelected(material); setTitle(material.title); setBody(material.body); setError(""); setOpen(true);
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

  return <section className="rail-drawer" aria-label="素材">
    <div className="rail-head">
      <button type="button" className="rail-drawer-toggle" aria-expanded={open}
        onClick={() => setOpen((value) => !value)}>
        <span className="rail-kicker">素材</span><em>{items.length} 条</em>
        <span className="rail-caret">{open ? "收起" : "展开"}</span>
      </button>
      <button type="button" className="rail-link" disabled={readOnly} onClick={startNew}>＋ 新建</button>
    </div>
    {open && <div id="rail-material-body" className="rail-drawer-body">
      <div className="rail-material-list">{items.map((item) => <button key={item.id} type="button"
        className={selected?.id === item.id ? "is-active" : ""} onClick={() => void select(item.id)}>{item.title}</button>)}
        {items.length === 0 && <p>还没有素材。素材是纯文本资料卡，只保存在本地书库。</p>}</div>
      <input aria-label="素材标题" placeholder="素材标题" value={title} onChange={(event) => setTitle(event.target.value)} />
      <textarea aria-label="素材正文" placeholder="纯文本资料，不执行 Markdown" value={body}
        onChange={(event) => setBody(event.target.value)} />
      {error && <p className="bible-error" role="alert">{error}</p>}
      <div className="rail-actions">
        <button type="button" className="secondary-button" onClick={startNew}>新素材</button>
        <button type="button" className="primary-button" disabled={busy || readOnly}
          onClick={() => void save()}>{selected ? "保存修改" : "创建素材"}</button>
      </div>
      {selected && (confirming ? <div className="rail-confirm">
        <p>删除《{selected.title}》？权威内容与会一并移除。</p>
        <div className="rail-actions"><button type="button" className="danger-button" disabled={busy}
          onClick={() => void remove()}>确认删除</button>
          <button type="button" className="secondary-button" onClick={() => setConfirming(false)}>取消</button></div>
      </div> : <button type="button" className="rail-link is-danger" disabled={readOnly}
        onClick={() => setConfirming(true)}>删除这条素材</button>)}
    </div>}
  </section>;
}

function kindLabel(kind: SearchResult["kind"]): string {
  return { chapter: "章节", material: "素材", setting: "设定", summary: "摘要", memory: "记忆" }[kind];
}
