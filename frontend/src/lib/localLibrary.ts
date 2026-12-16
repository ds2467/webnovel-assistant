/**
 * 提示词与知识卡的本地存储。
 * 第一版框架先保存在浏览器 localStorage（按 key 分开），后续可迁移到本地文件/后端。
 */

export interface PromptCard {
  id: string;
  title: string;
  category: string;
  content: string;
  updatedAt: string;
}

export interface KnowledgeCard {
  id: string;
  title: string;
  tag: string;
  content: string;
  updatedAt: string;
}

const PROMPT_KEY = "shimo.prompts.v1";
const KNOWLEDGE_KEY = "shimo.knowledge-cards.v1";

function readList<T>(key: string): T[] {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as T[]) : [];
  } catch {
    return [];
  }
}

function writeList<T>(key: string, items: T[]): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(items));
  } catch {
    // 隐私模式或配额不足时写入会失败：保留内存态即可，不阻断编辑。
  }
}

export function newLocalId(prefix: string): string {
  const random = typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID().slice(0, 8)
    : Math.random().toString(36).slice(2, 10);
  return `${prefix}-${Date.now().toString(36)}-${random}`;
}

export function loadPrompts(): PromptCard[] {
  return readList<PromptCard>(PROMPT_KEY);
}

export function savePrompts(items: PromptCard[]): void {
  writeList(PROMPT_KEY, items);
}

export function loadKnowledgeCards(): KnowledgeCard[] {
  return readList<KnowledgeCard>(KNOWLEDGE_KEY);
}

export function saveKnowledgeCards(items: KnowledgeCard[]): void {
  writeList(KNOWLEDGE_KEY, items);
}
