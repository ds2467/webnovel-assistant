import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { type WorkbenchApi } from "../api/client";
import type { KnowledgeCard, Project } from "../types";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";
import { ModuleHeader } from "./ModuleHeader";
import { messageOf } from "../lib/errors";
import { sortByUpdated } from "../lib/sort";

interface KnowledgeModuleProps {
  api: WorkbenchApi;
  project: Project | null;
  onContinue?: () => void;
  /** 账号菜单：显示在顶栏「知识卡」标题右侧；单机模式不传。 */
  accountMenu?: ReactNode;
}

interface CardDraft {
  title: string;
  tag: string;
  content: string;
}

const EMPTY_DRAFT: CardDraft = { title: "", tag: "", content: "" };

const ALL_TAG = "全部";
const UNCATEGORIZED_TAG = "未分类";

function tagOf(item: KnowledgeCard): string {
  return item.tag.trim() || UNCATEGORIZED_TAG;
}

function formatCardDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit" }).format(date);
}

/**
 * 「知识卡」模块：一个小知识库，用来收集整理写作技巧、结构与读书笔记，方便后期学习。
 * 网格卡片 + 弹窗编辑；数据由本地后端落盘到
 * %LOCALAPPDATA%/ShimoWritingWorkbench/library/knowledge-cards.json（重启后仍在）。
 */
export function KnowledgeModule({ api, project, onContinue, accountMenu }: KnowledgeModuleProps) {
  const [items, setItems] = useState<KnowledgeCard[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [activeTag, setActiveTag] = useState<string>(ALL_TAG);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState<CardDraft>(EMPTY_DRAFT);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [pageError, setPageError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setItems(sortByUpdated(await api.listKnowledgeCards()));
      setPageError("");
    } catch (err) {
      setItems([]);
      setPageError(messageOf(err, "知识卡读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  // 标签分类：按每个标签的卡片数量从多到少排列，未分类永远放最后。
  const tagCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of items) {
      const tag = tagOf(item);
      counts.set(tag, (counts.get(tag) ?? 0) + 1);
    }
    return [...counts.entries()].sort((a, b) => {
      if (a[0] === UNCATEGORIZED_TAG) return 1;
      if (b[0] === UNCATEGORIZED_TAG) return -1;
      return b[1] - a[1] || a[0].localeCompare(b[0], "zh-CN");
    });
  }, [items]);

  // 当前选中的标签被删空或改名后，自动回到「全部」，避免停在空列表上。
  useEffect(() => {
    if (activeTag !== ALL_TAG && !tagCounts.some(([tag]) => tag === activeTag)) {
      setActiveTag(ALL_TAG);
    }
  }, [activeTag, tagCounts]);

  const filtering = activeTag !== ALL_TAG || query.trim() !== "";

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return items.filter((item) => {
      if (activeTag !== ALL_TAG && tagOf(item) !== activeTag) return false;
      if (!keyword) return true;
      return `${item.title}\n${item.tag}\n${item.content}`.toLowerCase().includes(keyword);
    });
  }, [items, query, activeTag]);

  // 按标签分组展示：分组顺序跟随标签栏，组内保持「最近更新在前」。
  const groups = useMemo(() => {
    const buckets = new Map<string, KnowledgeCard[]>();
    for (const item of filtered) {
      const tag = tagOf(item);
      const bucket = buckets.get(tag);
      if (bucket) bucket.push(item);
      else buckets.set(tag, [item]);
    }
    return tagCounts
      .map(([tag]) => tag)
      .filter((tag) => buckets.has(tag))
      .map((tag) => ({ tag, cards: buckets.get(tag)! }));
  }, [filtered, tagCounts]);

  const clearFilters = () => {
    setActiveTag(ALL_TAG);
    setQuery("");
  };

  const openNew = () => {
    setEditingId(null);
    setDraft(EMPTY_DRAFT);
    setError("");
    setEditorOpen(true);
  };

  const openEdit = (item: KnowledgeCard) => {
    setEditingId(item.id);
    setDraft({ title: item.title, tag: item.tag, content: item.content });
    setError("");
    setEditorOpen(true);
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    const title = draft.title.trim();
    const content = draft.content.trim();
    if (!title || !content) {
      setError("标题和内容不能为空。");
      return;
    }
    const payload = { title, tag: draft.tag.trim(), content };
    setSaving(true);
    try {
      const saved = editingId
        ? await api.updateKnowledgeCard(editingId, payload)
        : await api.createKnowledgeCard(payload);
      setItems(sortByUpdated(items.filter((item) => item.id !== saved.id).concat(saved)));
      setEditorOpen(false);
      setError("");
      setPageError("");
    } catch (err) {
      setError(messageOf(err, "保存失败，请稍后重试。"));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (id: string) => {
    try {
      await api.deleteKnowledgeCard(id);
      setItems((current) => current.filter((item) => item.id !== id));
      setPageError("");
    } catch (err) {
      setPageError(messageOf(err, "删除失败，请稍后重试。"));
    }
  };

  return (
    <div className="module-page">
      <ModuleHeader title="知识卡" project={project} onContinue={onContinue} accountMenu={accountMenu} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">KNOWLEDGE CARDS</p>
              <h1>知识卡</h1>
              <p>一个小知识库：收集写作技巧、结构与读书笔记，整理成卡片方便随时回看学习。</p>
            </div>
            <div className="module-actions">
              <input aria-label="搜索知识卡" className="library-search module-search" placeholder="搜索知识卡…"
                value={query} onChange={(event) => setQuery(event.target.value)} />
              <button type="button" className="primary-button" onClick={openNew}>
                <Icon name="plus" />新建知识卡
              </button>
            </div>
          </div>

          {pageError && <p role="alert" className="form-error">{pageError}</p>}
          {!loading && items.length > 0 && (
            <div className="knowledge-tag-bar" role="group" aria-label="按标签筛选知识卡">
              <button type="button" className={`knowledge-tag-chip${activeTag === ALL_TAG ? " is-active" : ""}`}
                aria-pressed={activeTag === ALL_TAG} onClick={() => setActiveTag(ALL_TAG)}>
                全部<span>{items.length}</span>
              </button>
              {tagCounts.map(([tag, count]) => (
                <button key={tag} type="button"
                  className={`knowledge-tag-chip${activeTag === tag ? " is-active" : ""}`}
                  aria-pressed={activeTag === tag} onClick={() => setActiveTag(tag)}>
                  {tag}<span>{count}</span>
                </button>
              ))}
            </div>
          )}
          {!loading && items.length > 0 && filtering && (
            <p className="knowledge-filter-hint" role="status">
              找到 {filtered.length} 张知识卡
              <button type="button" className="knowledge-filter-clear" onClick={clearFilters}>清除筛选</button>
            </p>
          )}
          {loading ? (
            <p className="library-placeholder">正在读取本机知识卡…</p>
          ) : items.length === 0 ? (
            <div className="works-empty">
              <span className="works-empty-icon"><Icon name="cards" /></span>
              <h2>还没有知识卡</h2>
              <p>把写作技巧、结构方法或读书笔记整理成卡片，积累自己的写作知识库。</p>
              <div className="module-actions mt-5">
                <button type="button" className="primary-button" onClick={openNew}>
                  <Icon name="plus" />新建知识卡
                </button>
              </div>
            </div>
          ) : filtered.length === 0 ? (
            <p className="library-empty-list mt-6">没有匹配的知识卡</p>
          ) : (
            groups.map((group) => (
              <section key={group.tag} className="knowledge-group" aria-label={`${group.tag}，${group.cards.length} 张`}>
                <div className="knowledge-group-head">
                  <h2>{group.tag}</h2>
                  <span>{group.cards.length} 张</span>
                </div>
                <div className="cards-grid">
                  {group.cards.map((item) => (
                    <article key={item.id} className="knowledge-card">
                      <header>
                        <span className="knowledge-tag">{item.tag || UNCATEGORIZED_TAG}</span>
                        <span className="knowledge-date">{formatCardDate(item.updatedAt)}</span>
                      </header>
                      <h3>{item.title}</h3>
                      <p>{item.content}</p>
                      <footer>
                        <button type="button" onClick={() => openEdit(item)}>
                          <Icon name="edit" />编辑
                        </button>
                        <button type="button" className="is-danger" onClick={() => void remove(item.id)}>
                          <Icon name="trash" />删除
                        </button>
                      </footer>
                    </article>
                  ))}
                </div>
              </section>
            ))
          )}
          <p className="module-footnote">知识卡保存在本机应用数据目录，重启后仍在；不写入书库，也不随书库备份带出。</p>
        </div>
      </div>
      {editorOpen && (
        <ModalWindow label={editingId ? "编辑知识卡" : "新建知识卡"} title={editingId ? "编辑知识卡" : "新建知识卡"}
          panelClassName="knowledge-editor-panel" onClose={() => setEditorOpen(false)}>
          <form className="knowledge-editor-form" onSubmit={save}>
            <div className="knowledge-editor-meta grid gap-4 sm:grid-cols-[minmax(0,1fr)_180px]">
              <label className="field-label">标题
                <input className="text-field" value={draft.title} maxLength={120} placeholder="例如：三幕式结构"
                  onChange={(event) => setDraft({ ...draft, title: event.target.value })} />
              </label>
              <label className="field-label">标签
                <input className="text-field" value={draft.tag} maxLength={30} placeholder="如：结构 / 人物"
                  onChange={(event) => setDraft({ ...draft, tag: event.target.value })} />
              </label>
            </div>
            <label className="field-label knowledge-editor-content">内容
              <textarea className="library-textarea knowledge-editor-textarea" rows={12} value={draft.content}
                placeholder="记下这条写作技巧或读书笔记…"
                onChange={(event) => setDraft({ ...draft, content: event.target.value })} />
            </label>
            {error && <p role="alert" className="form-error">{error}</p>}
            <div className="modal-actions knowledge-editor-actions">
              <button type="button" className="secondary-button" onClick={() => setEditorOpen(false)}>取消</button>
              <button type="submit" className="primary-button" disabled={saving}>{saving ? "保存中…" : "保存"}</button>
            </div>
          </form>
        </ModalWindow>
      )}
    </div>
  );
}
