import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  ContextPreview,
  DraftGenerateResult,
  ModelConfigView,
} from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { HintTip } from "./HintTip";
import { PromptTemplatePicker } from "./PromptTemplatePicker";
import { AiStreamStatus } from "./AiStreamStatus";
import { messageOf } from "../lib/errors";
import { useAiStream } from "../lib/useAiStream";
import { appendQuoteToInstruction, type QuoteBlock } from "../lib/annotation";
import { QuoteDraftBlock } from "./QuoteDraftBlock";

interface DraftWorkspaceProps {
  projectId: string;
  chapter: ChapterMetadata | null;
  api: WorkbenchApi;
  readOnly: boolean;
  /** Right-rail tab visibility: fetch only while this tab is shown. */
  active?: boolean;
  /** P2-4：从正文选区「引用给助手」带来的引用块，随本次生成一起发送（仍需勾选确认）。 */
  quote?: QuoteBlock | null;
  onClearQuote?: () => void;
}

const READINESS_LABEL: Record<string, string> = {
  insufficient: "依据不足",
  provisional: "初步画像",
  ready: "样本充足",
};

/**
 * 2.0 A11 candidate-draft workspace. The author sees exactly what would be sent
 * (A14), opts in per generation, and the result becomes an AI candidate that
 * never touches the manuscript until the usual adoption step (A9).
 *
 * B1: generation streams over SSE — prose renders as it arrives, and the
 * author can cancel at any time (a cancelled call leaves no candidate).
 */
export function DraftWorkspace({ projectId, chapter, api, readOnly, active = true, quote = null, onClearQuote }: DraftWorkspaceProps) {
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [showConfig, setShowConfig] = useState(false);
  const [ledgerNonce, setLedgerNonce] = useState(0);
  const [instruction, setInstruction] = useState("");
  const [template, setTemplate] = useState({ templateTitle: "", templateContent: "" });
  const [maxChars, setMaxChars] = useState(1200);
  const [consent, setConsent] = useState(false);
  const { result, error, busy, liveText, run, cancel, setError } = useAiStream<DraftGenerateResult>();

  const reload = useCallback(async () => {
    try {
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        chapter ? api.getDraftContextPreview(projectId, chapter.id) : Promise.resolve(null),
      ]);
      setConfig(cfg);
      setPreview(ctx);
      setError("");
    } catch (err) {
      setError(messageOf(err, "读取草稿配置失败。"));
    }
  }, [api, projectId, chapter, setError]);

  useEffect(() => {
    if (active) void reload();
  }, [reload, active]);

  const generate = async () => {
    if (readOnly || !chapter) return;
    if (!consent) { setError("请确认发送本次上下文后再生成。"); return; }
    await run(
      ({ onDelta, signal }) => api.generateDraft(projectId, {
        chapterId: chapter.id,
        instruction: appendQuoteToInstruction(instruction, quote),
        ...(template.templateContent.trim()
          ? { templateTitle: template.templateTitle.trim(), templateContent: template.templateContent.trim() }
          : {}),
        maxChars,
        consentSendContext: true,
      }, { onDelta, signal }),
      { fallback: "草稿生成失败，请检查模型配置后重试。" },
    );
    setLedgerNonce((n) => n + 1);
  };

  if (!chapter) {
    return <section className="s1-section"><p className="s1-empty">请先打开一章正文，再生成候选草稿。</p></section>;
  }

  return (
    <section className="s1-section" aria-label="候选草稿">
      <div className="s1-section-heading">
        <h4>候选草稿 · {chapter.title}</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((v) => !v)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>

      {showConfig && <ModelSettingsPanel api={api} readOnly={readOnly} config={config} onConfigChange={setConfig} projectId={projectId} ledgerRefresh={ledgerNonce} />}

      <div>
        <p className="s1-hint"><HintTip>以下内容会发送给模型；正文原稿不会外发。你也可以在「风格」页签补充风格样本与禁用词。</HintTip></p>
        <div className="s1-context-list" aria-label="上下文预览">
          {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
            <details key={block.key} className="s1-context-block">
              <summary>{block.label}（{block.chars} 字）</summary>
              <p>{block.text}</p>
            </details>
          )) : <p className="s1-hint">暂无可用上下文，请先补充本章大纲或设定。</p>}
        </div>
        {preview && <p className="s1-hint">合计约 {preview.totalChars} 字 / {preview.estimatedPromptTokens} token；包含正文原稿：{preview.containsManuscript ? "是" : "否"}。</p>}
      </div>

      <PromptTemplatePicker api={api} value={template} onChange={setTemplate} disabled={readOnly || busy}
        hint="提示词模板库：选择草稿模板作为核心指令，也可不选直接填写附加要求。" />
      <QuoteDraftBlock quote={quote} onClear={onClearQuote} />
      <label>附加要求（可选）
        <input value={instruction} onChange={(e) => setInstruction(e.target.value)}
          placeholder="例如：冷静克制、对话多一点" aria-label="附加要求" maxLength={500} />
      </label>
      <label>篇幅上限（字）
        <input type="number" value={maxChars} onChange={(e) => setMaxChars(Number(e.target.value) || 1200)}
          min={200} max={4000} aria-label="篇幅上限" />
      </label>
      <label className="s1-consent">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} aria-label="确认发送上下文" />
        我确认发送上述上下文用于生成本章草稿
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" onClick={() => void generate()}
          disabled={busy || readOnly || !config?.keyConfigured || !consent}>
          {busy ? "生成中…" : "生成候选草稿"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && !readOnly && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
      </div>

      <AiStreamStatus busy={busy} liveText={liveText} label="正在生成草稿" />

      {error && <p className="s1-error" role="alert">{error}</p>}

      {result && <div className="s1-result" aria-label="生成结果">
        <h4>生成结果（已存入候选，正文未改动）</h4>
        <p className="s1-hint">
          模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          {result.readinessLevel && ` · 风格依据：${READINESS_LABEL[result.readinessLevel] ?? result.readinessLevel}`}
        </p>
        <pre className="s1-draft-text">{result.text}</pre>
        {result.truncated && <p className="s1-warn" role="status">
          模型输出达到长度上限，本次草稿可能不完整；已存入候选并标记，采纳时只能追加到末尾，请核对结尾后再使用。
        </p>}
        {result.filteredHits.length > 0 && <p className="s1-warn" role="status">
          提交前过滤：发现 {result.filteredHits.length} 处禁用词（{result.filteredHits.map((h) => h.term).join("、")}）。采纳前请人工核对。
        </p>}
        {result.note && <p className="s1-hint">{result.note}</p>}
        <p className="s1-hint"><HintTip>草稿已存入「候选」面板，可查看差异、采纳或忽略；采纳前正文不会被修改。</HintTip></p>
      </div>}
    </section>
  );
}
