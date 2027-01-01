import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  ContextPreview,
  DeflavorGenerateResult,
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

interface DeflavorWorkspaceProps {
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

/**
 * 2.0 right-rail extension: AI de-flavor (去味).
 * Rewrites the whole open chapter to strip AI-flavored prose while keeping
 * facts, names and dialogue meaning. The rewrite is stored only as an AI
 * candidate: the manuscript changes only if the author adopts "替换正文".
 *
 * B1: streams over SSE with live prose, cancel and retry.
 */
export function DeflavorWorkspace({ projectId, chapter, api, readOnly, active = true, quote = null, onClearQuote }: DeflavorWorkspaceProps) {
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [showConfig, setShowConfig] = useState(false);
  const [ledgerNonce, setLedgerNonce] = useState(0);
  const [instruction, setInstruction] = useState("");
  const [template, setTemplate] = useState({ templateTitle: "", templateContent: "" });
  const [consent, setConsent] = useState(false);
  const { result, error, busy, liveText, run, cancel, setError } = useAiStream<DeflavorGenerateResult>();

  const reload = useCallback(async () => {
    try {
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        chapter ? api.getDeflavorContextPreview(projectId, chapter.id) : Promise.resolve(null),
      ]);
      setConfig(cfg);
      setPreview(ctx);
      setError("");
    } catch (err) {
      setError(messageOf(err, "读取去味配置失败。"));
    }
  }, [api, projectId, chapter, setError]);

  useEffect(() => {
    if (active) void reload();
  }, [reload, active]);

  const generate = async () => {
    if (readOnly || !chapter) return;
    if (!consent) { setError("请确认发送本次上下文后再去味。"); return; }
    await run(
      ({ onDelta, signal }) => api.generateDeflavor(projectId, {
        chapterId: chapter.id,
        instruction: appendQuoteToInstruction(instruction, quote),
        ...(template.templateContent.trim()
          ? { templateTitle: template.templateTitle.trim(), templateContent: template.templateContent.trim() }
          : {}),
        consentSendContext: true,
      }, { onDelta, signal }),
      { fallback: "去味生成失败，请检查模型配置后重试。" },
    );
    setLedgerNonce((n) => n + 1);
  };

  if (!chapter) {
    return <section className="s1-section"><p className="s1-empty">请先打开一章正文，再开始去味改写。</p></section>;
  }

  const emptyChapter = chapter.wordCount === 0;
  const bodyBlock = preview?.blocks.find((block) => block.key === "manuscript_body");

  return (
    <section className="s1-section" aria-label="AI 去味">
      <div className="s1-section-heading">
        <h4>去味 · {chapter.title}</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((v) => !v)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>

      {showConfig && <ModelSettingsPanel api={api} readOnly={readOnly} config={config} onConfigChange={setConfig} projectId={projectId} ledgerRefresh={ledgerNonce} />}

      <div>
        <p className="s1-hint"><HintTip>去味会携带本章整章正文与风格参数（可逐块核对）；改写只进候选，采纳前正文不变。单次上限 6000 字。</HintTip></p>
        <div className="s1-context-list" aria-label="去味上下文预览">
          {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
            <details key={block.key} className="s1-context-block">
              <summary>{block.label}（{block.chars} 字）</summary>
              <p>{block.text}</p>
            </details>
          )) : <p className="s1-hint">暂无可用上下文，请先打开一章正文。</p>}
        </div>
        {preview && (
          <p className="s1-hint">
            合计约 {preview.totalChars} 字 / {preview.estimatedPromptTokens} token；包含本章正文：
            {preview.containsManuscript ? `是（${bodyBlock?.chars ?? 0} 字）` : "否"}。
          </p>
        )}
      </div>

      <PromptTemplatePicker api={api} value={template} onChange={setTemplate} disabled={readOnly || busy}
        hint="提示词模板库：选择去味模板作为核心指令，也可不选直接填写附加要求。" />
      <QuoteDraftBlock quote={quote} onClear={onClearQuote} />
      <label>去味附加要求（可选）
        <input value={instruction} onChange={(e) => setInstruction(e.target.value)}
          placeholder="例如：保留对白语气、少用成语" aria-label="去味附加要求" maxLength={300} />
      </label>
      <label className="s1-consent">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} aria-label="确认发送去味上下文" />
        我确认发送上述上下文（含本章正文）用于去味改写
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" onClick={() => void generate()}
          disabled={busy || readOnly || !config?.keyConfigured || !consent || emptyChapter}>
          {busy ? "改写中…" : "生成去味候选"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && !readOnly && !emptyChapter && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
        {emptyChapter && <span className="s1-hint">本章尚无正文，请先写内容再来去味。</span>}
      </div>

      <AiStreamStatus busy={busy} liveText={liveText} label="正在去味改写" />

      {error && <p className="s1-error" role="alert">{error}</p>}

      {result && <div className="s1-result" aria-label="去味结果">
        <h4>去味结果（已存入候选，正文未改动）</h4>
        <p className="s1-hint">
          模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          · 原 {result.originalChars} 字 → 改写 {result.rewrittenChars} 字
        </p>
        <pre className="s1-draft-text">{result.text}</pre>
        {result.filteredHits.length > 0 && <p className="s1-warn" role="status">
          提交前过滤：发现 {result.filteredHits.length} 处禁用词（{result.filteredHits.map((h) => h.term).join("、")}）。采纳前请人工核对。
        </p>}
        {result.note && <p className="s1-hint">{result.note}</p>}
        <p className="s1-hint"><HintTip>去味改写已存入「候选」面板；采纳时选「替换正文」即可整章替换，采纳前正文不变，采纳后可回滚。</HintTip></p>
      </div>}
    </section>
  );
}
