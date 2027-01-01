import { memo, useMemo, type ReactNode } from "react";
import { parseInline, parseMarkdown, type MarkdownBlock } from "../editor/markdown";

function renderInline(text: string): ReactNode[] {
  return parseInline(text).map((token, index) => {
    if (token.type === "strong") return <strong key={index}>{token.text}</strong>;
    if (token.type === "em") return <em key={index}>{token.text}</em>;
    if (token.type === "code") return <code key={index}>{token.text}</code>;
    if (token.type === "del") return <del key={index}>{token.text}</del>;
    return <span key={index}>{token.text}</span>;
  });
}

function renderBlock(block: MarkdownBlock, index: number): ReactNode {
  if (block.kind === "heading") {
    const level = Math.min(4, Math.max(1, block.level));
    const children = renderInline(block.text);
    if (level === 1) return <h1 key={index}>{children}</h1>;
    if (level === 2) return <h2 key={index}>{children}</h2>;
    if (level === 3) return <h3 key={index}>{children}</h3>;
    return <h4 key={index}>{children}</h4>;
  }
  if (block.kind === "quote") {
    return <blockquote key={index}>{block.text.split("\n").map((line, i) => (
      <span key={i} className="markdown-source-line">{renderInline(line)}{i < block.text.split("\n").length - 1 ? "\n" : ""}</span>
    ))}</blockquote>;
  }
  if (block.kind === "list") {
    const items = block.items.map((item, i) => <li key={i}>{renderInline(item)}</li>);
    return block.ordered ? <ol key={index}>{items}</ol> : <ul key={index}>{items}</ul>;
  }
  if (block.kind === "code") {
    return <pre key={index} className="markdown-code"><code>{block.text}</code></pre>;
  }
  if (block.kind === "rule") return <hr key={index} />;
  return <p key={index}>{renderInline(block.text)}</p>;
}

/** Rendered Markdown view of the plain-text manuscript (never writes back). */
export const MarkdownPreview = memo(function MarkdownPreview({ source }: { source: string }) {
  // Parsing the whole chapter on every unrelated render made typing lag; the
  // memo keeps it tied to the source text only.
  const blocks = useMemo(() => parseMarkdown(source), [source]);
  if (blocks.length === 0) {
    return <p className="markdown-empty">正文为空，输入内容后这里会即时显示 Markdown 预览。</p>;
  }
  return <div className="markdown-body">{blocks.map(renderBlock)}</div>;
});

interface MarkdownPreviewPaneProps {
  source: string;
  onClose: () => void;
}

/** Split-view side pane: live Markdown preview while the manuscript stays plain text. */
export function MarkdownPreviewPane({ source, onClose }: MarkdownPreviewPaneProps) {
  return (
    <aside className="markdown-pane" aria-label="Markdown 即时预览">
      <header className="markdown-pane-head">
        <span className="markdown-pane-title">Markdown 预览</span>
        <em>存储仍为纯文本</em>
        <button type="button" className="markdown-pane-close" aria-label="关闭 Markdown 预览"
          title="关闭预览（Ctrl+Shift+M）" onClick={onClose}>×</button>
      </header>
      <div className="markdown-pane-body" role="document" aria-label="Markdown 预览内容">
        <MarkdownPreview source={source} />
      </div>
    </aside>
  );
}
