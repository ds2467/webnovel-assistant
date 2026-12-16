import { useMemo, useState, type FormEvent } from "react";
import type { Project } from "../types";
import {
  loadKnowledgeCards, newLocalId, saveKnowledgeCards, type KnowledgeCard,
} from "../lib/localLibrary";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";
import { ModuleHeader } from "./ModuleHeader";

interface KnowledgeModuleProps {
  project: Project | null;
  onContinue?: () => void;
}

interface CardDraft {
  title: string;
  tag: string;
  content: string;
}

const EMPTY_DRAFT: CardDraft = { title: "", tag: "", content: "" };

function sortByUpdated(items: KnowledgeCard[]): KnowledgeCard[] {
  return [...items].sort((left, right) => right.updatedAt.localeCompare(left.updatedAt));
}

function formatCardDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit" }).format(date);
}

/**
 * 「知识卡」模块：一个小知识库，用来收集整理写作技巧、结构与读书笔记，方便后期学习。
 * 网格卡片 + 弹窗编辑；数据暂存在浏览器本地存储。
 */
export function KnowledgeModule({ project, onContinue }: KnowledgeModuleProps) {
  const [items, setItems] = useState<KnowledgeCard[]>(() => sortByUpdated(loadKnowledgeCards()));
  const [query, setQuery] = useState("");
  const [editorOpen, setEditorOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState<CardDraft>(EMPTY_DRAFT);
  const [error, setError] = useState("");

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    if (!keyword) return items;
    return items.filter((item) =>
      `${item.title}\n${item.tag}\n${item.content}`.toLowerCase().includes(keyword));
  }, [items, query]);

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

  const save = (event: FormEvent) => {
    event.preventDefault();
    const title = draft.title.trim();
    const content = draft.content.trim();
    if (!title || !content) {
      setError("标题和内容不能为空。");
      return;
    }
    const updatedAt = new Date().toISOString();
    const tag = draft.tag.trim();
    const next = editingId
      ? items.map((item) => item.id === editingId ? { ...item, title, tag, content, updatedAt } : item)
      : [{ id: newLocalId("card"), title, tag, content, updatedAt }, ...items];
    const sorted = sortByUpdated(next);
    saveKnowledgeCards(sorted);
    setItems(sorted);
    setEditorOpen(false);
    setError("");
  };

  const remove = (id: string) => {
    const next = items.filter((item) => item.id !== id);
    saveKnowledgeCards(next);
    setItems(next);
  };

  return (
    <div className="module-page">
      <ModuleHeader title="知识卡" project={project} onContinue={onContinue} />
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

          {items.length === 0 ? (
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
            <div className="cards-grid">
              {filtered.map((item) => (
                <article key={item.id} className="knowledge-card">
                  <header>
                    <span className="knowledge-tag">{item.tag || "未分类"}</span>
                    <span className="knowledge-date">{formatCardDate(item.updatedAt)}</span>
                  </header>
                  <h3>{item.title}</h3>
                  <p>{item.content}</p>
                  <footer>
                    <button type="button" onClick={() => openEdit(item)}>
                      <Icon name="edit" />编辑
                    </button>
                    <button type="button" className="is-danger" onClick={() => remove(item.id)}>
                      <Icon name="trash" />删除
                    </button>
                  </footer>
                </article>
              ))}
            </div>
          )}
          <p className="module-footnote">知识卡目前保存在本机浏览器，后续可同步到本地文件或书库索引。</p>
        </div>
      </div>
      {editorOpen && (
        <ModalWindow label={editingId ? "编辑知识卡" : "新建知识卡"} title={editingId ? "编辑知识卡" : "新建知识卡"}
          onClose={() => setEditorOpen(false)}>
          <form className="space-y-4 pt-4" onSubmit={save}>
            <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_140px]">
              <label className="field-label">标题
                <input className="text-field" value={draft.title} maxLength={120} placeholder="例如：三幕式结构"
                  onChange={(event) => setDraft({ ...draft, title: event.target.value })} />
              </label>
              <label className="field-label">标签
                <input className="text-field" value={draft.tag} maxLength={30} placeholder="如：结构 / 人物"
                  onChange={(event) => setDraft({ ...draft, tag: event.target.value })} />
              </label>
            </div>
            <label className="field-label">内容
              <textarea className="library-textarea" rows={8} value={draft.content}
                placeholder="记下这条写作技巧或读书笔记…"
                onChange={(event) => setDraft({ ...draft, content: event.target.value })} />
            </label>
            {error && <p role="alert" className="form-error">{error}</p>}
            <div className="modal-actions">
              <button type="button" className="secondary-button" onClick={() => setEditorOpen(false)}>取消</button>
              <button type="submit" className="primary-button">保存</button>
            </div>
          </form>
        </ModalWindow>
      )}
    </div>
  );
}
