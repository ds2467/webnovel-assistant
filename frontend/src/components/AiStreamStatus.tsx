import { HintTip } from "./HintTip";

interface AiStreamStatusProps {
  /** True while a streaming generation is in flight. */
  busy: boolean;
  /** Text received so far from delta frames (document mode). */
  liveText?: string;
  /** Received character count for progress mode (structured output). */
  chars?: number;
  /**
   * "document": prose flows show the streaming text as it arrives.
   * "progress": structured (JSON) flows cannot be rendered mid-flight, so
   * only the received character count is shown.
   */
  mode?: "document" | "progress";
  /** Heading verb, e.g. "正在生成草稿" / "正在生成细纲". */
  label?: string;
}

/**
 * Live status block for a streaming generation (B1). Renders nothing when
 * idle so consumers can mount it unconditionally next to the action row.
 */
export function AiStreamStatus({ busy, liveText = "", chars, mode = "document", label = "正在生成" }: AiStreamStatusProps) {
  if (!busy) return null;
  const received = chars ?? liveText.length;
  const waiting = received === 0;
  return (
    <div className="s1-result s1-stream" aria-label="流式生成中" aria-live="polite" role="status">
      <h4>
        <span className="s1-stream-dot" aria-hidden="true" />
        {label}…
        {waiting ? "（等待模型响应）" : `（已收到 ${received} 字）`}
      </h4>
      {mode === "document" && (
        waiting
          ? <p className="s1-hint"><HintTip>已连接模型，正在等待首字输出；生成过程中可随时点「取消生成」，不会留下半成品。</HintTip></p>
          : <pre className="s1-draft-text s1-stream-text">{liveText}</pre>
      )}
      {mode === "progress" && (
        <p className="s1-hint">模型正在输出结构化结果，完成后一次性展示；可随时取消。</p>
      )}
    </div>
  );
}
