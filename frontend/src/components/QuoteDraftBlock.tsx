import type { QuoteBlock } from "../lib/annotation";

interface QuoteBlockProps {
  quote: QuoteBlock | null | undefined;
  onClear?: () => void;
}

/**
 * P2-4：进入助手工作面输入区的引用块——标明来源（章节 + 段落范围）与被引用原文，
 * 生成时随附加要求/侧重一起发送；可一键移除。仍然需要勾选该工作面的确认项才会发送。
 */
export function QuoteDraftBlock({ quote, onClear }: QuoteBlockProps) {
  if (!quote) return null;
  return (
    <div className="quote-draft" role="note" aria-label="引用给助手的选段">
      <div className="quote-draft-head">
        <span className="quote-draft-source">引用 · {quote.source}</span>
        {onClear && (
          <button type="button" className="quote-draft-clear" aria-label="移除引用"
            onClick={onClear}>×</button>
        )}
      </div>
      <blockquote className="quote-draft-text">{quote.text}</blockquote>
      <p className="quote-draft-hint">生成时会随本次要求一起发送，仍需勾选下方确认项。</p>
    </div>
  );
}
