/**
 * Small, dependency-free Markdown parser for the live preview pane.
 * The manuscript is still stored as plain text; this only renders a view and
 * never feeds HTML strings into the DOM (tokens are rendered as React nodes).
 */
export type InlineTokenType = "text" | "strong" | "em" | "code" | "del";

export interface InlineToken {
  type: InlineTokenType;
  text: string;
}

export type MarkdownBlock =
  | { kind: "heading"; level: number; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "quote"; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "code"; lang: string; text: string }
  | { kind: "rule" };

const INLINE_PATTERN = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^~\n]+~~|\*[^*\n]+\*|_[^_\n]+_)/g;

/** Tokenize inline emphasis, inline code and strikethrough. */
export function parseInline(source: string): InlineToken[] {
  if (!source) return [];
  const tokens: InlineToken[] = [];
  let last = 0;
  INLINE_PATTERN.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = INLINE_PATTERN.exec(source)) !== null) {
    if (match.index > last) tokens.push({ type: "text", text: source.slice(last, match.index) });
    const raw = match[0];
    if (raw.startsWith("`")) {
      tokens.push({ type: "code", text: raw.slice(1, -1) });
    } else if (raw.startsWith("**") || raw.startsWith("__")) {
      tokens.push({ type: "strong", text: raw.slice(2, -2) });
    } else if (raw.startsWith("~~")) {
      tokens.push({ type: "del", text: raw.slice(2, -2) });
    } else {
      tokens.push({ type: "em", text: raw.slice(1, -1) });
    }
    last = match.index + raw.length;
  }
  if (last < source.length) tokens.push({ type: "text", text: source.slice(last) });
  return tokens;
}

/**
 * Parse block structure. Plain prose lines each become their own paragraph,
 * matching how Chinese manuscripts separate paragraphs by a single newline.
 */
export function parseMarkdown(source: string): MarkdownBlock[] {
  const lines = (source ?? "").replace(/\r\n?/g, "\n").split("\n");
  const blocks: MarkdownBlock[] = [];
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    const trimmed = line.trim();
    if (!trimmed) {
      index += 1;
      continue;
    }
    const fence = /^```\s*([\w-]*)\s*$/.exec(trimmed);
    if (fence) {
      const codeLines: string[] = [];
      index += 1;
      while (index < lines.length && !/^```\s*$/.test(lines[index].trim())) {
        codeLines.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) index += 1;
      blocks.push({ kind: "code", lang: fence[1] ?? "", text: codeLines.join("\n") });
      continue;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(trimmed);
    if (heading) {
      blocks.push({ kind: "heading", level: Math.min(6, heading[1].length), text: heading[2].trim() });
      index += 1;
      continue;
    }
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      blocks.push({ kind: "rule" });
      index += 1;
      continue;
    }
    if (/^\s*>\s?/.test(lines[index])) {
      const quoteLines: string[] = [];
      while (index < lines.length && /^\s*>\s?/.test(lines[index])) {
        quoteLines.push(lines[index].replace(/^\s*>\s?/, ""));
        index += 1;
      }
      blocks.push({ kind: "quote", text: quoteLines.join("\n") });
      continue;
    }
    const unordered = /^[-*+]\s+(.*)$/.exec(trimmed);
    const ordered = /^\d+[.)]\s+(.*)$/.exec(trimmed);
    if (unordered || ordered) {
      const isOrdered = Boolean(ordered);
      const items: string[] = [];
      while (index < lines.length) {
        const candidate = lines[index].trim();
        const hit = isOrdered ? /^\d+[.)]\s+(.*)$/.exec(candidate) : /^[-*+]\s+(.*)$/.exec(candidate);
        if (!hit) break;
        items.push(hit[1]);
        index += 1;
      }
      blocks.push({ kind: "list", ordered: isOrdered, items });
      continue;
    }
    blocks.push({ kind: "paragraph", text: trimmed });
    index += 1;
  }
  return blocks;
}
