import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  ContextPreview,
  ModelConfigView,
  ReviewResult,
} from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { HintTip } from "./HintTip";
import { PromptTemplatePicker } from "./PromptTemplatePicker";
import { AiStreamStatus } from "./AiStreamStatus";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { appendQuoteToInstruction, type QuoteBlock } from "../lib/annotation";
import { QuoteDraftBlock } from "./QuoteDraftBlock";

interface ReviewWorkspaceProps {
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
 * 2.0 A11 extension: AI review in the right-rail assistant slot.
 * Sends a bounded snapshot (chapter body + settings + card + summaries) and
 * lists suspicious points only — it never rewrites the chapter or stores
 * findings, and cites which entries it leaned on.
 *
 * B1: streams over SSE (progress mode — findings arrive as one structured result).
 */
export function ReviewWorkspace({ projectId, chapter, api, readOnly, active = true, quote = null, onClearQuote }: ReviewWorkspaceProps) {
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [result, setResult] = useState<ReviewResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showConfig, setShowConfig] = useState(false);
  const [ledgerNonce, setLedgerNonce] = useState(0);
  const [focus, setFocus] = useState("");
  const [template, setTemplate] = useState({ templateTitle: "", templateContent: "" });
  const [consent, setConsent] = useState(false);
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  const reload = useCallback(async () => {
    try {
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        chapter ? api.getReviewContextPreview(projectId, chapter.id) : Promise.resolve(null),
      ]);
      setConfig(cfg);
      setPreview(ctx);
      setError("");
    } catch (err) {
      setError(messageOf(err, "读取审查配置失败。"));
    }
  }, [api, projectId, chapter]);

  useEffect(() => {
    if (active) void reload();
  }, [reload, active]);

  const generate = async () => {
    if (readOnly || !chapter) return;
    if (!consent) { setError("请确认发送本次上下文后再审查。"); return; }
    const controller = begin();
    setBusy(true); setError(""); setResult(null); setLiveChars(0);
    try {
      const next = await api.generateReview(projectId, {
        chapterId: chapter.id,
        focus: appendQuoteToInstruction(focus, quote),
        ...(template.templateContent.trim()
          ? { templateTitle: template.templateTitle.trim(), templateContent: template.templateContent.trim() }
          : {}),
        consentSendContext: true,
      }, {
        signal: controller.signal,
        onDelta: (text) => setLiveChars((value) => value + text.length),
      });
      setResult(next);
    } catch (err) {
      setError(streamFailureMessage(err, "AI 审查失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy(false);
      setLiveChars(0);
      setLedgerNonce((n) => n + 1);
    }
  };

  if (!chapter) {
    return <section className="s1-section"><p className="s1-empty">请先打开一章正文，再开始 AI 审查。</p></section>;
  }

  return (
    <section className="s1-section" aria-label="AI 审查">
      <div className="s1-section-heading">
        <h4>AI 审查 · {chapter.title}</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((v) => !v)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>

      {showConfig && <ModelSettingsPanel api={api} readOnly={readOnly} config={config} onConfigChange={setConfig} projectId={projectId} ledgerRefresh={ledgerNonce} />}

      <div>
        <p className="s1-hint"><HintTip>审查会携带本章正文与设定、章卡、前文摘要；只列出可疑点，不判错误，不改写正文。</HintTip></p>
        <div className="s1-context-list" aria-label="审查上下文预览">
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
            {preview.containsManuscript ? "是" : "否"}。
          </p>
        )}
      </div>

      <PromptTemplatePicker api={api} value={template} onChange={setTemplate} disabled={readOnly || busy}
        hint="提示词模板库：选择审查模板作为核心指令，也可不选直接填写审查侧重。" />
      <QuoteDraftBlock quote={quote} onClear={onClearQuote} />
      <label>审查侧重（可选）
        <input value={focus} onChange={(e) => setFocus(e.target.value)}
          placeholder="例如：时间线、人物动机、前后衔接" aria-label="审查侧重" maxLength={300} />
      </label>
      <label className="s1-consent">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} aria-label="确认发送审查上下文" />
        我确认发送上述上下文（含本章正文）用于 AI 审查
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" onClick={() => void generate()}
          disabled={busy || readOnly || !config?.keyConfigured || !consent}>
          {busy ? "审查中…" : "开始 AI 审查"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && !readOnly && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
      </div>

      <AiStreamStatus busy={busy} mode="progress" chars={liveChars} label="正在审查" />

      {error && <p className="s1-error" role="alert">{error}</p>}

      {result && <div className="s1-result" aria-label="审查结果">
        <h4>审查结果（只报可疑点，未改动正文）</h4>
        <p className="s1-hint">
          模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          · 可疑点 {result.findings.length} 条
        </p>
        <p className="s1-cited" aria-label="引用条目">
          {result.citedEntries.length > 0
            ? `引用条目：${result.citedEntries.join("、")}`
            : "未直接引用特定条目；可展开上方上下文核对涉及的设定与人物。"}
        </p>
        {result.findings.length === 0
          ? <p className="s1-hint">未发现可疑点。</p>
          : <ul className="s1-findings" aria-label="可疑点清单">
            {result.findings.map((finding, index) => (
              <li key={`${finding.category}-${index}`} className="s1-finding">
                <header>
                  <strong>{finding.category}</strong>
                  {finding.source && <span>引用：{finding.source}</span>}
                </header>
                {finding.excerpt && <blockquote>{finding.excerpt}</blockquote>}
                <p>{finding.reason}</p>
                {finding.suggestion && <p className="s1-hint">核对方向：{finding.suggestion}</p>}
              </li>
            ))}
          </ul>}
        {result.note && <p className="s1-hint">{result.note}</p>}
        <p className="s1-hint"><HintTip>以上只为可疑点，不构成结论；正文未被修改，请以原文为准核对。</HintTip></p>
      </div>}
    </section>
  );
}

