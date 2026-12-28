import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { type WorkbenchApi } from "../api/client";
import type { Project, PromptCard } from "../types";
import { Icon } from "./Icon";
import { MarketPanel } from "./MarketDialog";
import { ModuleHeader } from "./ModuleHeader";
import { messageOf } from "../lib/errors";
import { sortByUpdated } from "../lib/sort";

interface PromptModuleProps {
  api: WorkbenchApi;
  project: Project | null;
  onContinue?: () => void;
  /** 账号菜单：显示在顶栏「技能」标题右侧；单机模式不传。 */
  accountMenu?: ReactNode;
}

interface PromptDraft {
  title: string;
  category: string;
  content: string;
}

const EMPTY_DRAFT: PromptDraft = { title: "", category: "", content: "" };
const ALL_CATEGORY = "全部";
const UNCATEGORIZED = "未分类";

function draftOf(item: PromptCard): PromptDraft {
  return { title: item.title, category: item.category, content: item.content };
}

function categoryOf(item: PromptCard): string {
  return item.category.trim() || UNCATEGORIZED;
}

function previewOf(content: string): string {
  const compact = content.replace(/\s+/g, " ").trim();
  return compact.length > 84 ? `${compact.slice(0, 84)}…` : compact;
}

/**
 * 「技能」模块：管理我自己总结的写作技能模板（原「提示词」板块）。
 * 布局参考写域：左侧是「我的 / 广场」切换、搜索、分类标签与技能卡片列表，
 * 右侧是技能详情与编辑区；数据由本地后端落盘到
 * %LOCALAPPDATA%/ShimoWritingWorkbench/library/prompts.json（重启后仍在，
 * 不依赖桌面 WebView 的浏览器存储）。
 */
export function PromptModule({ api, project, onContinue, accountMenu }: PromptModuleProps) {
  const [items, setItems] = useState<PromptCard[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [draft, setDraft] = useState<PromptDraft>(EMPTY_DRAFT);
  const [editing, setEditing] = useState(false);
  const [tab, setTab] = useState<"mine" | "plaza">("mine");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const [activeCategory, setActiveCategory] = useState(ALL_CATEGORY);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [restoring, setRestoring] = useState(false);

  const applySelection = useCallback((list: PromptCard[], preferredId: string | null) => {
    const sorted = sortByUpdated(list);
    setItems(sorted);
    const chosen = sorted.find((item) => item.id === preferredId) ?? sorted[0] ?? null;
    if (chosen) {
      setActiveId(chosen.id);
      setDraft(draftOf(chosen));
    } else {
      setActiveId(null);
      setDraft(EMPTY_DRAFT);
    }
    setEditing(false);
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listPrompts();
      applySelection(list, null);
      setError("");
    } catch (err) {
      setItems([]);
      setActiveId(null);
      setEditing(false);
      setError(messageOf(err, "技能读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api, applySelection]);

  useEffect(() => {
    void load();
  }, [load]);

  const categoryCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of items) {
      const category = categoryOf(item);
      counts.set(category, (counts.get(category) ?? 0) + 1);
    }
    return [...counts.entries()].sort((a, b) => {
      if (a[0] === UNCATEGORIZED) return 1;
      if (b[0] === UNCATEGORIZED) return -1;
      return b[1] - a[1] || a[0].localeCompare(b[0], "zh-CN");
    });
  }, [items]);

  useEffect(() => {
    if (activeCategory !== ALL_CATEGORY && !categoryCounts.some(([category]) => category === activeCategory)) {
      setActiveCategory(ALL_CATEGORY);
    }
  }, [activeCategory, categoryCounts]);

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return items.filter((item) => {
      if (activeCategory !== ALL_CATEGORY && categoryOf(item) !== activeCategory) return false;
      if (!keyword) return true;
      return `${item.title}\n${item.category}\n${item.content}`.toLowerCase().includes(keyword);
    });
  }, [items, query, activeCategory]);

  const selected = useMemo(
    () => (activeId ? items.find((item) => item.id === activeId) ?? null : null),
    [items, activeId],
  );

  const selectItem = (item: PromptCard) => {
    setActiveId(item.id);
    setDraft(draftOf(item));
    setEditing(false);
    setError("");
    setNotice("");
  };

  const startNew = () => {
    setTab("mine");
    setActiveId(null);
    setDraft(EMPTY_DRAFT);
    setEditing(true);
    setError("");
    setNotice("");
  };

  const startEdit = () => {
    if (!selected) return;
    setDraft(draftOf(selected));
    setEditing(true);
    setError("");
    setNotice("");
  };

  const cancelEdit = () => {
    if (selected) {
      setDraft(draftOf(selected));
    } else {
      setDraft(EMPTY_DRAFT);
    }
    setEditing(false);
    setError("");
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
      setEditing(false);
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
      } else {
        setActiveId(null);
        setDraft(EMPTY_DRAFT);
      }
      setEditing(false);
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

  const renderDetail = () => {
    if (loading) {
      return <p className="library-placeholder">正在读取本机技能…</p>;
    }
    if (editing) {
      return (
        <form onSubmit={save} className="skills-edit-form" aria-label={activeId ? "编辑技能" : "新建技能"}>
          <p className="skills-detail-kicker">{activeId ? "编辑技能" : "新建技能"}</p>
          <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_200px]">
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
            <textarea className="library-textarea" rows={14} value={draft.content}
              placeholder="把技能正文记在这里…"
              onChange={(event) => { setDraft({ ...draft, content: event.target.value }); setNotice(""); }} />
          </label>
          {error && <p role="alert" className="form-error">{error}</p>}
          <div className="library-actions">
            <button type="button" className="secondary-button" onClick={cancelEdit} disabled={saving}>取消</button>
            <span className="flex-1" />
            {notice && <span role="status" className="library-status">{notice}</span>}
            <button type="submit" className="primary-button" disabled={saving}>{saving ? "保存中…" : "保存"}</button>
          </div>
        </form>
      );
    }
    if (selected) {
      return (
        <article className="skills-detail">
          <header className="skills-detail-head">
            <div>
              <p className="skills-detail-kicker">
                {selected.category || UNCATEGORIZED} · {selected.builtin ? "内置模板" : "我的技能"}
              </p>
              <h2>{selected.title}</h2>
            </div>
            <div className="skills-detail-actions">
              <button type="button" className="secondary-button" onClick={startEdit}>
                <Icon name="edit" />编辑
              </button>
              <button type="button" className="secondary-button library-danger" onClick={() => void remove()}
                disabled={saving}>
                <Icon name="trash" />删除技能
              </button>
            </div>
          </header>
          {notice && <p role="status" className="skills-detail-status">{notice}</p>}
          {error && <p role="alert" className="form-error">{error}</p>}
          <section className="skills-detail-section">
            <h3>内容</h3>
            <p className="skills-detail-content">{selected.content}</p>
          </section>
          <p className="skills-detail-foot">保存在本机应用数据目录，不写入书库，也不随备份带出。</p>
        </article>
      );
    }
    return (
      <div className="skills-empty">
        <span className="works-empty-icon"><Icon name="spark" /></span>
        <h2>还没有技能</h2>
        <p>把常用的开头、大纲或润色模板记在这里，写新章节时随手取用。</p>
        {error && <p role="alert" className="form-error">{error}</p>}
        <div className="module-actions mt-5">
          <button type="button" className="primary-button" onClick={startNew}>
            <Icon name="plus" />新建技能
          </button>
          <button type="button" className="secondary-button" onClick={() => void restoreBuiltins()}
            disabled={restoring}>
            <Icon name="spark" />恢复内置模板
          </button>
        </div>
      </div>
    );
  };

  return (
    <div className="module-page">
      <ModuleHeader title="技能" project={project} onContinue={onContinue} accountMenu={accountMenu} />
      <div className="skills-page">
        <header className="skills-topbar">
          <div className="skills-topbar-main">
            <h1>技能</h1>
            <div className="skills-tabs" role="tablist" aria-label="技能视图">
              <button type="button" role="tab" aria-selected={tab === "mine"}
                className={`skills-tab ${tab === "mine" ? "is-active" : ""}`}
                onClick={() => setTab("mine")}>我的</button>
              <button type="button" role="tab" aria-selected={tab === "plaza"}
                className={`skills-tab ${tab === "plaza" ? "is-active" : ""}`}
                onClick={() => setTab("plaza")}>广场</button>
            </div>
          </div>
          <div className="skills-topbar-actions">
            <button type="button" className="secondary-button" onClick={() => void restoreBuiltins()}
              disabled={restoring || loading}>
              <Icon name="spark" />{restoring ? "恢复中…" : "恢复内置模板"}
            </button>
            <button type="button" className="primary-button" onClick={startNew}>
              <Icon name="plus" />新建技能
            </button>
          </div>
        </header>

        {tab === "plaza" ? (
          <div className="skills-plaza">
            <MarketPanel api={api} heading="模板与插件" onLibraryChanged={() => { void load(); }} />
          </div>
        ) : (
          <div className="skills-split">
            <aside className="skills-list-pane" aria-label="技能列表">
              <div className="skills-search">
                <Icon name="search" />
                <input aria-label="搜索技能" placeholder="搜索技能" value={query}
                  onChange={(event) => setQuery(event.target.value)} />
              </div>
              <div className="skills-chips" aria-label="技能分类筛选">
                <button type="button" aria-pressed={activeCategory === ALL_CATEGORY}
                  className={`skills-chip ${activeCategory === ALL_CATEGORY ? "is-active" : ""}`}
                  onClick={() => setActiveCategory(ALL_CATEGORY)}>
                  全部<span>{items.length}</span>
                </button>
                {categoryCounts.map(([category, count]) => (
                  <button key={category} type="button" aria-pressed={activeCategory === category}
                    className={`skills-chip ${activeCategory === category ? "is-active" : ""}`}
                    onClick={() => setActiveCategory(category)}>
                    {category}<span>{count}</span>
                  </button>
                ))}
              </div>
              <div className="skills-list-scroll">
                {loading ? (
                  <p className="library-empty-list">正在读取…</p>
                ) : filtered.length === 0 ? (
                  <p className="library-empty-list">
                    {items.length === 0 ? "还没有技能，点击右上角「新建技能」开始。" : "没有匹配的技能"}
                  </p>
                ) : (
                  <ul className="skills-cards" aria-label="技能卡片">
                    {filtered.map((item) => {
                      const isActive = activeId === item.id;
                      return (
                        <li key={item.id}>
                          <button type="button" aria-pressed={isActive && !editing}
                            className={`skills-card ${isActive ? "is-active" : ""}`}
                            onClick={() => selectItem(item)}>
                            <span className="skills-card-head">
                              <strong>{item.title}</strong>
                              {isActive && editing ? (
                                <em className="skills-card-flag">编辑中</em>
                              ) : item.builtin ? (
                                <em className="skills-card-flag">内置</em>
                              ) : null}
                            </span>
                            <span className="skills-card-desc">{previewOf(item.content)}</span>
                            <span className="skills-card-meta">
                              <span>{item.category || UNCATEGORIZED}</span>
                              <span>{isActive && !editing ? "当前查看" : ""}</span>
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </aside>
            <section className="skills-detail-pane" aria-label="技能编辑">
              {renderDetail()}
            </section>
          </div>
        )}
      </div>
    </div>
  );
}