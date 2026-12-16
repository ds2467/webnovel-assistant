import { useMemo, useState, type FormEvent } from "react";
import type { Project } from "../types";
import { loadPrompts, newLocalId, savePrompts, type PromptCard } from "../lib/localLibrary";
import { Icon } from "./Icon";
import { ModuleHeader } from "./ModuleHeader";

interface PromptModuleProps {
  project: Project | null;
  onContinue?: () => void;
}

interface PromptDraft {
  title: string;
  category: string;
  content: string;
}

const EMPTY_DRAFT: PromptDraft = { title: "", category: "", content: "" };

function sortByUpdated(items: PromptCard[]): PromptCard[] {
  return [...items].sort((left, right) => right.updatedAt.localeCompare(left.updatedAt));
}

/**
 * 「提示词」模块：管理我自己总结的提示词模板。
 * 左侧列表（可搜索）+ 右侧编辑区；数据暂存在浏览器本地存储，后续可迁移到本地文件。
 */
export function PromptModule({ project, onContinue }: PromptModuleProps) {
  const [items, setItems] = useState<PromptCard[]>(() => sortByUpdated(loadPrompts()));
  const [activeId, setActiveId] = useState<string | null>(() => sortByUpdated(loadPrompts())[0]?.id ?? null);
  const [draft, setDraft] = useState<PromptDraft>(() => {
    const first = sortByUpdated(loadPrompts())[0];
    return first ? { title: first.title, category: first.category, content: first.content } : EMPTY_DRAFT;
  });
  const [editing, setEditing] = useState(() => loadPrompts().length > 0);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    if (!keyword) return items;
    return items.filter((item) =>
      `${item.title}\n${item.category}\n${item.content}`.toLowerCase().includes(keyword));
  }, [items, query]);

  const selectItem = (item: PromptCard) => {
    setActiveId(item.id);
    setDraft({ title: item.title, category: item.category, content: item.content });
    setEditing(true);
    setError("");
    setNotice("");
  };

  const startNew = () => {
    setActiveId(null);
    setDraft(EMPTY_DRAFT);
    setEditing(true);
    setError("");
    setNotice("");
  };

  const save = (event?: FormEvent) => {
    event?.preventDefault();
    const title = draft.title.trim();
    const content = draft.content.trim();
    if (!title || !content) {
      setError("标题和内容不能为空。");
      setNotice("");
      return;
    }
    const updatedAt = new Date().toISOString();
    let next: PromptCard[];
    let savedId = activeId;
    if (activeId && items.some((item) => item.id === activeId)) {
      next = items.map((item) => item.id === activeId
        ? { ...item, title, category: draft.category.trim(), content, updatedAt }
        : item);
    } else {
      savedId = newLocalId("prompt");
      next = [{ id: savedId, title, category: draft.category.trim(), content, updatedAt }, ...items];
    }
    next = sortByUpdated(next);
    savePrompts(next);
    setItems(next);
    setActiveId(savedId);
    setDraft({ title, category: draft.category.trim(), content });
    setEditing(true);
    setError("");
    setNotice("已保存到本机");
  };

  const remove = () => {
    if (!activeId) return;
    const next = items.filter((item) => item.id !== activeId);
    savePrompts(next);
    setItems(next);
    const fallback = next[0];
    if (fallback) {
      setActiveId(fallback.id);
      setDraft({ title: fallback.title, category: fallback.category, content: fallback.content });
      setEditing(true);
    } else {
      setActiveId(null);
      setDraft(EMPTY_DRAFT);
      setEditing(false);
    }
    setError("");
    setNotice(next.length === 0 ? "" : "已删除，已切到下一条");
  };

  const showEditor = editing || items.length > 0;

  return (
    <div className="module-page">
      <ModuleHeader title="提示词" project={project} onContinue={onContinue} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">PROMPTS</p>
              <h1>提示词</h1>
              <p>整理你自己总结的提示词模板（大纲、开头、润色等）；目前保存在本机浏览器，后续可换成书库本地文件。</p>
            </div>
            <div className="module-actions">
              <button type="button" className="primary-button" onClick={startNew}>
                <Icon name="plus" />新建提示词
              </button>
            </div>
          </div>

          {!showEditor ? (
            <div className="works-empty">
              <span className="works-empty-icon"><Icon name="spark" /></span>
              <h2>还没有提示词</h2>
              <p>把常用的开头、大纲或润色模板记在这里，写新章节时随手取用。</p>
              <div className="module-actions mt-5">
                <button type="button" className="primary-button" onClick={startNew}>
                  <Icon name="plus" />新建提示词
                </button>
              </div>
            </div>
          ) : (
            <div className="library-split">
              <aside className="library-list" aria-label="提示词列表">
                <input aria-label="搜索提示词" className="library-search" placeholder="搜索提示词…"
                  value={query} onChange={(event) => setQuery(event.target.value)} />
                {filtered.length === 0 ? (
                  <p className="library-empty-list">没有匹配的提示词</p>
                ) : (
                  <ul>
                    {filtered.map((item) => (
                      <li key={item.id}>
                        <button type="button" aria-pressed={activeId === item.id && editing}
                          className={`library-item ${activeId === item.id && editing ? "is-active" : ""}`}
                          onClick={() => selectItem(item)}>
                          <strong>{item.title}</strong>
                          <small>{item.category || "未分类"}</small>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </aside>
              <section className="library-editor" aria-label="提示词编辑">
                {editing ? (
                  <form onSubmit={save} className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_160px]">
                      <label className="field-label">标题
                        <input className="text-field" value={draft.title} maxLength={120}
                          placeholder="例如：番茄爆款大纲模板"
                          onChange={(event) => { setDraft({ ...draft, title: event.target.value }); setNotice(""); }} />
                      </label>
                      <label className="field-label">分类
                        <input className="text-field" value={draft.category} maxLength={40}
                          placeholder="如：大纲 / 开头"
                          onChange={(event) => { setDraft({ ...draft, category: event.target.value }); setNotice(""); }} />
                      </label>
                    </div>
                    <label className="field-label">内容
                      <textarea className="library-textarea" rows={12} value={draft.content}
                        placeholder="把提示词正文记在这里…"
                        onChange={(event) => { setDraft({ ...draft, content: event.target.value }); setNotice(""); }} />
                    </label>
                    {error && <p role="alert" className="form-error">{error}</p>}
                    <div className="library-actions">
                      {activeId && (
                        <button type="button" className="secondary-button library-danger" onClick={remove}>
                          <Icon name="trash" />删除提示词
                        </button>
                      )}
                      <span className="flex-1" />
                      {notice && <span role="status" className="library-status">{notice}</span>}
                      <button type="submit" className="primary-button">保存</button>
                    </div>
                  </form>
                ) : (
                  <p className="library-placeholder">从左侧选择一条提示词，或点击「新建提示词」。</p>
                )}
              </section>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
