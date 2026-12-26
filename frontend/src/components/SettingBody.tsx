import type { ReactNode } from "react";

/** Parsed block from a setting entry's markdown body. */
export type SettingBlock =
  | { kind: "heading"; level: number; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "quote"; source: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "table"; header: string[]; rows: string[][] }
  | { kind: "pre"; lines: string[] };

const CJK = /[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]/;
const BULLET = /^\s*[-*+]\s+/;
const ORDERED = /^\s*\d+[.、)]\s+/;
const RULE = /^(?:-{3,}|\*{3,}|_{3,})$/;

function joinLines(lines: string[]): string {
  let out = "";
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) continue;
    if (!out) { out = line; continue; }
    const prev = out[out.length - 1];
    const next = line[0];
    out += CJK.test(prev) || CJK.test(next) ? line : ` ${line}`;
  }
  return out;
}

/** Strip lightweight markdown inline syntax (bold / links / code spans) for plain reading. */
export function cleanInline(text: string): string {
  return text
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/__(.+?)__/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

function splitRow(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function isSeparatorRow(cells: string[]): boolean {
  return cells.length > 0 && cells.every((cell) => /^:?-{1,}:?$/.test(cell));
}

export function parseSettingBody(source: string): SettingBlock[] {
  return parseSettingLines(source.replace(/\r\n?/g, "\n").split("\n"));
}

function parseSettingLines(lines: string[]): SettingBlock[] {
  const blocks: SettingBlock[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) { i += 1; continue; }

    if (trimmed.startsWith("```")) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) { codeLines.push(lines[i]); i += 1; }
      if (i < lines.length) i += 1;
      if (codeLines.some((item) => item.trim())) blocks.push({ kind: "pre", lines: codeLines });
      continue;
    }

    if (RULE.test(trimmed)) { i += 1; continue; }

    const heading = /^(#{1,6})\s+(.*)$/.exec(trimmed);
    if (heading) {
      const text = cleanInline(heading[2].replace(/\s+#+\s*$/, ""));
      if (text) blocks.push({ kind: "heading", level: heading[1].length, text });
      i += 1;
      continue;
    }

    if (/^>\s?/.test(trimmed)) {
      const quoteLines: string[] = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ""));
        i += 1;
      }
      blocks.push({ kind: "quote", source: quoteLines.join("\n") });
      continue;
    }

    if (trimmed.startsWith("|")) {
      const tableLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) { tableLines.push(lines[i]); i += 1; }
      const rows = tableLines.map(splitRow).filter((cells) => !isSeparatorRow(cells));
      if (rows.length > 0) {
        const [header, ...body] = rows;
        blocks.push({ kind: "table", header: header.map(cleanInline), rows: body.map((row) => row.map(cleanInline)) });
      }
      continue;
    }

    const bullet = BULLET.test(line);
    const ordered = !bullet && ORDERED.test(line);
    if (bullet || ordered) {
      const items: string[] = [];
      while (i < lines.length) {
        const cur = lines[i];
        if (!cur.trim()) {
          const next = lines[i + 1];
          const nextIsItem = next !== undefined && (ordered ? !BULLET.test(next) && ORDERED.test(next) : BULLET.test(next));
          if (nextIsItem) { i += 1; continue; }
          break;
        }
        const marker = ordered ? ORDERED.exec(cur) : BULLET.exec(cur);
        if (marker) {
          items.push(cur.slice(marker[0].length).trim());
          i += 1;
          continue;
        }
        if (items.length > 0 && /^\s+/.test(cur)) {
          items[items.length - 1] = joinLines([items[items.length - 1], cur]);
          i += 1;
          continue;
        }
        break;
      }
      const cleaned = items.map(cleanInline).filter(Boolean);
      if (cleaned.length > 0) blocks.push({ kind: "list", ordered, items: cleaned });
      continue;
    }

    const paraLines: string[] = [];
    while (i < lines.length) {
      const cur = lines[i];
      const t = cur.trim();
      if (!t) break;
      if (t.startsWith("```") || t.startsWith("|") || /^#{1,6}\s/.test(t) || /^>\s?/.test(t) || RULE.test(t)) break;
      if (BULLET.test(cur) || ORDERED.test(cur)) break;
      paraLines.push(cur);
      i += 1;
    }
    if (paraLines.length > 0) {
      const text = cleanInline(joinLines(paraLines));
      if (text) blocks.push({ kind: "paragraph", text });
    } else {
      i += 1;
    }
  }
  return blocks;
}

/** One-line excerpt of a setting body, used in collapsed cards and keyword search. */
export function settingBodyPreview(body: string, maxLength = 96): string {
  const plain = cleanInline(
    body
      .replace(/```[\s\S]*?```/g, " ")
      .split("\n")
      .filter((line) => !/^\s*\|?\s*:?-{2,}/.test(line))
      .map((line) => line
        .replace(/^\s*>\s?/, "")
        .replace(/^#{1,6}\s+/, "")
        .replace(/^\s*[-*+]\s+/, "")
        .replace(/^\s*\d+[.、)]\s+/, "")
        .replace(/\|/g, " "))
      .join(" "),
  );
  return plain.length > maxLength ? `${plain.slice(0, maxLength)}…` : plain;
}

function renderBlock(block: SettingBlock, key: number): ReactNode {
  switch (block.kind) {
    case "heading": {
      const level = Math.min(6, Math.max(3, block.level));
      return <p key={key} className={`setting-body-heading setting-body-h${level}`}>{block.text}</p>;
    }
    case "paragraph":
      return <p key={key} className="setting-body-para">{block.text}</p>;
    case "quote":
      return (
        <blockquote key={key} className="setting-body-quote">
          {parseSettingBody(block.source).map((child, index) => renderBlock(child, index))}
        </blockquote>
      );
    case "list": {
      const Tag = block.ordered ? "ol" : "ul";
      return (
        <Tag key={key} className={`setting-body-list ${block.ordered ? "is-ordered" : ""}`}>
          {block.items.map((item, index) => <li key={index}>{item}</li>)}
        </Tag>
      );
    }
    case "table":
      return (
        <div key={key} className="setting-body-table-wrap">
          <table className="setting-body-table">
            <thead>
              <tr>{block.header.map((cell, index) => <th key={index}>{cell}</th>)}</tr>
            </thead>
            {block.rows.length > 0 && (
              <tbody>
                {block.rows.map((row, rowIndex) => (
                  <tr key={rowIndex}>
                    {block.header.map((_, cellIndex) => <td key={cellIndex}>{row[cellIndex] ?? ""}</td>)}
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      );
    case "pre":
      return <pre key={key} className="setting-body-pre">{block.lines.join("\n")}</pre>;
  }
}

/** Structured, readable view of a setting entry body. */
export function SettingBodyView({ blocks }: { blocks: SettingBlock[] }) {
  return <div className="setting-body">{blocks.map((block, index) => renderBlock(block, index))}</div>;
}