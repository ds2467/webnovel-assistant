import type { SettingEntry } from "../types";

/** Inline term kinds: character entries vs every other glossary/setting entry. */
export type InlineTermKind = "character" | "glossary";

export interface InlineTerm {
  key: string;
  text: string;
  kind: InlineTermKind;
  entry: SettingEntry;
}

export interface InlineMatch {
  start: number;
  end: number;
  term: InlineTerm;
}

export interface ParagraphSpan {
  start: number;
  end: number;
}

export interface SourceLine {
  text: string;
  start: number;
}

/** Guard against pathological chapters with hundreds of repeated names. */
export const MAX_INLINE_MATCHES = 600;

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Flatten bible entries into highlightable terms: primary name plus aliases.
 * The first entry owning a given text wins so duplicate aliases stay stable;
 * longer terms come first so "青冥宗长老" beats "青冥宗" at the same offset.
 */
export function collectInlineTerms(entries: readonly SettingEntry[]): InlineTerm[] {
  const seen = new Set<string>();
  const terms: InlineTerm[] = [];
  for (const entry of entries) {
    if (!entry || typeof entry.name !== "string" || !entry.name.trim()) continue;
    const kind: InlineTermKind = entry.type === "character" ? "character" : "glossary";
    for (const raw of [entry.name, ...(entry.aliases ?? [])]) {
      const text = typeof raw === "string" ? raw.trim() : "";
      if (!text || seen.has(text)) continue;
      seen.add(text);
      terms.push({ key: `${entry.id}:${text}`, text, kind, entry });
    }
  }
  return terms.sort((left, right) => right.text.length - left.text.length);
}

/** Non-overlapping, longest-first literal matches of terms inside a chapter body. */
export function findInlineMatches(
  body: string,
  terms: readonly InlineTerm[],
  limit = MAX_INLINE_MATCHES,
): InlineMatch[] {
  if (!body || terms.length === 0 || limit <= 0) return [];
  const ordered = [...terms].sort((left, right) => right.text.length - left.text.length);
  const byText = new Map<string, InlineTerm>();
  for (const term of ordered) if (!byText.has(term.text)) byText.set(term.text, term);
  const texts = [...byText.keys()];
  if (texts.length === 0) return [];
  const pattern = new RegExp(texts.map(escapeRegExp).join("|"), "g");
  const matches: InlineMatch[] = [];
  let found: RegExpExecArray | null;
  while ((found = pattern.exec(body)) !== null && matches.length < limit) {
    if (found[0].length === 0) {
      pattern.lastIndex += 1;
      continue;
    }
    const term = byText.get(found[0]);
    if (!term) continue;
    matches.push({ start: found.index, end: found.index + found[0].length, term });
  }
  matches.sort((left, right) => left.start - right.start);
  return matches;
}

/** Split text on "\n" while preserving each line's absolute start offset. */
export function splitSourceLines(body: string): SourceLine[] {
  const lines: SourceLine[] = [];
  if (!body) return [{ text: "", start: 0 }];
  let start = 0;
  while (start <= body.length) {
    const next = body.indexOf("\n", start);
    if (next < 0) {
      lines.push({ text: body.slice(start), start });
      break;
    }
    lines.push({ text: body.slice(start, next), start });
    start = next + 1;
    if (start === body.length) {
      lines.push({ text: "", start });
      break;
    }
  }
  return lines;
}

/** Paragraph blocks: each non-empty line counts as one paragraph (Chinese manuscript style). */
export function paragraphSpans(body: string): ParagraphSpan[] {
  return splitSourceLines(body)
    .filter((line) => line.text.trim().length > 0)
    .map((line) => ({ start: line.start, end: line.start + line.text.length }));
}

/** Index into paragraphSpans() for a caret offset; blank lines keep the previous paragraph lit. */
export function paragraphIndexAt(body: string, offset: number): number {
  const spans = paragraphSpans(body);
  if (spans.length === 0) return -1;
  const clamped = Math.max(0, Math.min(offset, body.length));
  let candidate = -1;
  for (let index = 0; index < spans.length; index += 1) {
    const span = spans[index];
    if (clamped >= span.start && clamped <= span.end) return index;
    if (span.start > clamped) break;
    candidate = index;
  }
  return candidate;
}

/** The match covering a caret offset, used by keyboard-driven lookup. */
export function matchAtOffset(matches: readonly InlineMatch[], offset: number): InlineMatch | null {
  for (const match of matches) {
    if (offset >= match.start && offset < match.end) return match;
    if (match.start > offset) break;
  }
  return null;
}
