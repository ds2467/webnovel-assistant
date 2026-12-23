import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { Project, PromptCard } from "../types";
import { Icon } from "./Icon";
import { MarketDialog } from "./MarketDialog";
import { ModuleHeader } from "./ModuleHeader";

interface PromptModuleProps {
  api: WorkbenchApi;
  project: Project | null;
  onContinue?: () => void;
  /** 账号菜单：显示在顶栏「提示词」标题右侧；单机模式不传。 */
  accountMenu?: ReactNode;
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

function draftOf(item: PromptCard): PromptDraft {
  return { title: item.title, category: item.category, content: item.content };
}

/**
 * 「提示词」模块：管理我自己总结的提示词模板。
 * 左侧列表（可搜索）+ 右侧编辑区；数据由本地后端落盘到
 * %LOCALAPPDATA%/ShimoWritingWorkbench/library/prompts.json（重启后仍在，
 * 不依赖桌面 WebView 的浏览器存储）。
 */
export function PromptModule({ api, project, onContinue, accountMenu }: PromptModuleProps) {
  const [items, setItems] = useState<PromptCard[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [draft, setDraft] = useState<PromptDraft>(EMPTY_DRAFT);
  const [editing, setEditing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [restoring, setRestoring] = useState(false);
  const [marketOpen, setMarketOpen] = useState(false);

  const applySelection = useCallback((list: PromptCard[], preferredId: string | null) => {
    const sorted = sortByUpdated(list);
    setItems(sorted);
    const chosen = sorted.find((item) => item.id === preferredId) ?? sorted[0] ?? null;
    if (chosen) {
      setActiveId(chosen.id);
      setDraft(draftOf(chosen));
      setEditing(true);
    } else {
      setActiveId(null);
      setDraft(EMPTY_DRAFT);
      setEditing(false);
    }
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listPrompts();
      applySelection(list, null);
      setError("");
    } catch (err) {
      setItems([]);
      setEditing(false);
      setError(messageOf(err, "提示词读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api, applySelection]);

  useEffect(() => {
    void load();
  }, [load]);

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    if (!keyword) return items;
    return items.filter((item) =>
      `${item.title}\n${item.category}\n${item.content}`.toLowerCase().includes(keyword));
  }, [items, query]);

  const selectItem = (item: PromptCard) => {
    setActiveId(item.id);
    setDraft(draftOf(item));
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

  const save = async (event?: FormEvent) => {
    event?.preventDefault();
    if (saving) return;
    const title = draft.title.trim();
    const content = draft.content.trim();
    if (!title || !content) {
      setError("标题和内容不能为空。");
      setNotice("");
      return;
    }
    const payload = { title, category: draft.category.trim(), content };
    setSaving(true);
    try {
      const exists = activeId !== null && items.some((item) => item.id === activeId);
      const saved = exists && activeId
        ? await api.updatePrompt(activeId, payload)
        : await api.createPrompt(payload);
      setItems(sortByUpdated(items.filter((item) => item.id !== saved.id).concat(saved)));
      setActiveId(saved.id);
      setDraft(draftOf(saved));
      setEditing(true);
      setError("");
      setNotice("已保存到本机");
    } catch (err) {
      setError(messageOf(err, "保存失败，请稍后重试。"));
      setNotice("");
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!activeId || saving) return;
    setSaving(true);
    try {
      await api.deletePrompt(activeId);
      const next = items.filter((item) => item.id !== activeId);
      setItems(next);
      const fallback = next[0];
      if (fallback) {
        setActiveId(fallback.id);
        setDraft(draftOf(fallback));
        setEditing(true);
      } else {
        setActiveId(null);
        setDraft(EMPTY_DRAFT);
        setEditing(false);
      }
      setError("");
      setNotice(next.length === 0 ? "" : "已删除，已切到下一条");
    } catch (err) {
      setError(messageOf(err, "删除失败，请稍后重试。"));
    } finally {
      setSaving(false);
    }
  };

  const restoreBuiltins = async () => {
    if (restoring || saving) return;
    setRestoring(true);
    try {
      const list = await api.restoreBuiltinPrompts();
      const before = items.length;
      applySelection(list, activeId);
      setError("");
      setNotice(list.length > before ? `已补回 ${list.length - before} 条内置模板` : "内置模板已齐全");
    } catch (err) {
      setError(messageOf(err, "恢复内置模板失败，请稍后重试。"));
      setNotice("");
    } finally {
      setRestoring(false);
    }
  };

  const showEditor = editing || items.length > 0;

  return (
    <div className="module-page">
      <ModuleHeader title="提示词" project={project} onContinue={onContinue} accountMenu={accountMenu} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">PROMPTS</p>
              <h1>提示词</h1>
              <p>整理和复用提示词模板（大纲、开头、润色等）。首次使用已内置一批通用模板，可自由修改；保存在本机应用数据目录，不写入书库，也不随备份带出。</p>
            </div>
            <div className="module-actions">
              <button type="button" className="secondary-button" onClick={() => setMarketOpen(true)}>
                <Icon name="spark" />模板与插件市场
              </button>
              <button type="button" className="secondary-button" onClick={() => void restoreBuiltins()}
                disabled={restoring || loading}>
                <Icon name="spark" />{restoring ? "恢复中…" : "恢复内置模板"}
              </button>
              <button type="button" className="primary-button" onClick={startNew}>
                <Icon name="plus" />新建提示词
              </button>
            </div>
          </div>

          {loading ? (
            <p className="library-placeholder">正在读取本机提示词…</p>
          ) : !showEditor ? (
            <div className="works-empty">
              <span className="works-empty-icon"><Icon name="spark" /></span>
              <h2>还没有提示词</h2>
              <p>把常用的开头、大纲或润色模板记在这里，写新章节时随手取用。</p>
              {error && <p role="alert" className="form-error">{error}</p>}
              <div className="module-actions mt-5">
                <button type="button" className="primary-button" onClick={startNew}>
                  <Icon name="plus" />新建提示词
                </button>
                <button type="button" className="secondary-button" onClick={() => void restoreBuiltins()}
                  disabled={restoring}>
                  <Icon name="spark" />恢复内置模板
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
                          <strong>{item.title}{item.builtin && <em className="library-builtin-badge">内置</em>}</strong>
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
                        <button type="button" className="secondary-button library-danger" onClick={() => void remove()}
                          disabled={saving}>
                          <Icon name="trash" />删除提示词
                        </button>
                      )}
                      <span className="flex-1" />
                      {notice && <span role="status" className="library-status">{notice}</span>}
                      <button type="submit" className="primary-button" disabled={saving}>{saving ? "保存中…" : "保存"}</button>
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
      <MarketDialog open={marketOpen} onClose={() => setMarketOpen(false)} api={api}
        onLibraryChanged={() => { void load(); setNotice("模板库已更新，列表已刷新。"); }} />
    </div>
  );
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}