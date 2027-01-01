/**
 * P2-4 行内标注与「引用给助手」的纯函数工具：
 * 段落定位、引用块格式化、把引文拼进生成请求的附加要求、批注定位点计算。
 * 批注数据沿用既有审稿批注文档（review-notes），不新增后端契约。
 */
import type { ReviewNote } from "../types";

/** 引用给助手的目标工作面（右栏 A 组四个 AI 页签）。 */
export type QuoteTarget = "continue" | "review" | "deflavor" | "draft";

export interface QuoteBlock {
  /** 每次引用递增的令牌，让工作面识别「新的引用」并替换旧块。 */
  token: number;
  tab: QuoteTarget;
  text: string;
  /** 来源标注：如「第 3 章 雨夜 · 第 2–4 段」。 */
  source: string;
}

/** 后端 review-notes 合同上限：quote ≤ 1000、body ≤ 4000。 */
export const QUOTE_MAX_CHARS = 1000;
export const NOTE_BODY_MAX_CHARS = 4000;

export function paragraphNumberAt(body: string, offset: number): number {
  const clamped = Math.max(0, Math.min(offset, body.length));
  let count = 1;
  for (let index = 0; index < clamped; index += 1) {
    if (body.charCodeAt(index) === 10) count += 1;
  }
  return count;
}

/** 选区起止所在的段落范围（按换行分段，1 起）。 */
export function paragraphRangeText(body: string, start: number, end: number): string {
  const first = paragraphNumberAt(body, start);
  const last = paragraphNumberAt(body, Math.max(start, end - 1));
  return first === last ? `第 ${first} 段` : `第 ${first}–${last} 段`;
}

/** 引用来源：章节序号/标题 + 段落范围。 */
export function quoteSourceLabel(
  chapterOrder: number | undefined,
  chapterTitle: string,
  body: string,
  start: number,
  end: number,
): string {
  const chapter = chapterOrder && chapterOrder > 0
    ? `第 ${chapterOrder} 章 ${chapterTitle}`
    : chapterTitle;
  return `${chapter} · ${paragraphRangeText(body, start, end)}`;
}

/** 按后端 quote 上限裁剪（超出时保留前段并以省略号收尾）。 */
export function clipQuote(text: string, limit = QUOTE_MAX_CHARS): string {
  const clean = text.trim();
  return clean.length <= limit ? clean : `${clean.slice(0, limit - 1)}…`;
}

/**
 * 把引用块拼进生成请求的附加要求 / 审查侧重：引用随本次请求一起发送，
 * 生成动作仍走既有同意门禁与候选制，不绕过确认。
 */
export function appendQuoteToInstruction(
  instruction: string,
  quote: { source: string; text: string } | null | undefined,
): string {
  if (!quote) return instruction;
  const block = `【引用 ${quote.source}】${quote.text.trim()}`;
  const base = instruction.trim();
  return base ? `${base}\n\n${block}` : block;
}

/** 在正文里找摘录的第 `occurrence` 次出现；找不到返回 -1。 */
export function locateQuote(body: string, quote: string, occurrence = 0): number {
  const needle = quote.trim();
  if (!needle) return -1;
  let offset = body.indexOf(needle);
  let index = 0;
  while (offset >= 0 && index < occurrence) {
    offset = body.indexOf(needle, offset + needle.length);
    index += 1;
  }
  return offset;
}

/** 同一个位置的多个批注点需要错开，否则会完全重叠而无法点选。 */
const DOT_STACK_PX = 16;

export interface AnnotationDot {
  noteId: string;
  offset: number;
  /** 相对正文内容顶部的像素位置（未减滚动偏移）。 */
  top: number;
}

/** 计算当前章待处理批注在正文中的边缘定位点；无法测量（隐藏/无布局）时跳过。 */
export function computeAnnotationDots(
  body: string,
  notes: readonly ReviewNote[],
  measure: (offset: number) => number | null,
): AnnotationDot[] {
  const dots: AnnotationDot[] = [];
  // 同一摘录可能出现多次：按出现次序分派，避免所有点都锚到第一段。
  const occurrences = new Map<string, number>();
  const usedOffsets = new Map<number, number>();
  for (const note of notes) {
    if (note.status !== "open") continue;
    const needle = note.quote.trim();
    const nth = occurrences.get(needle) ?? 0;
    occurrences.set(needle, nth + 1);
    let offset = locateQuote(body, note.quote, nth);
    if (offset < 0) offset = locateQuote(body, note.quote, 0);
    if (offset < 0) continue;
    const base = measure(offset);
    if (base === null || !Number.isFinite(base)) continue;
    const stacked = usedOffsets.get(offset) ?? 0;
    usedOffsets.set(offset, stacked + 1);
    dots.push({ noteId: note.id, offset, top: base + stacked * DOT_STACK_PX });
  }
  return dots;
}

/** 批注摘录的短预览（用于输入框上方与列表里的引文一行显示）。 */
export function quotePreview(text: string, limit = 80): string {
  const clean = text.replace(/\s+/g, " ").trim();
  return clean.length <= limit ? clean : `${clean.slice(0, limit - 1)}…`;
}
