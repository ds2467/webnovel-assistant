import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  ContextPreview,
  ModelConfigView,
  RewriteAction,
  RewriteGenerateResult,
  StyleImitationProfile,
  StylePreset,
} from "../types";
import { ModalWindow } from "./ModalWindow";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { PromptTemplatePicker } from "./PromptTemplatePicker";
import { AiStreamStatus } from "./AiStreamStatus";
import { messageOf } from "../lib/errors";
import { useAiStream } from "../lib/useAiStream";

export interface SelectionTarget {
  start: number;
  end: number;
  text: string;
}

interface SelectionRewriteDialogProps {
  projectId: string;
  chapter: ChapterMetadata;
  api: WorkbenchApi;
  readOnly: boolean;
  initialAction: RewriteAction;
  selection: SelectionTarget;
  onClose: () => void;
  /** Replace the selection locally (snapshot first); resolves true when saved. */
  onApply: (selection: SelectionTarget, replacement: string) => Promise<boolean>;
}

const ACTIONS: readonly { key: RewriteAction; label: string; hint: string }[] = [
  { key: "expand", label: "扩写", hint: "补充细节，篇幅约 1.5–2 倍" },
  { key: "shrink", label: "缩写", hint: "保留关键信息，更紧凑" },
  { key: "polish", label: "润色", hint: "修正表达，保持原意" },
  { key: "dialogue", label: "改写对话", hint: "让对白更口语、更有张力" },
  { key: "style", label: "文风转换", hint: "保留原意与事实，只切换到目标文风（内置预设或已保存的参考文风）" },
];

const FALLBACK_PRESETS: StylePreset[] = [
  { id: "ancient", label: "古风", description: "" },
  { id: "urban", label: "都市", description: "" },
  { id: "suspense", label: "悬疑", description: "" },
];

/**
 * P0-1: selection-scoped AI rewrite dialog.
 * Sends only the selected excerpt + chapter task / character names (previewed
 * here). The result is shown for review and only changes the manuscript when
 * the author clicks「替换选区」; Workbench snapshots first so it can be rolled back.
 *
 * B1: streams over SSE — the rewritten excerpt renders as it arrives and can
 * be cancelled without touching the manuscript.
 */
export function SelectionRewriteDialog({
  projectId, chapter, api, readOnly, initialAction, selection, onClose, onApply,
}: SelectionRewriteDialogProps) {
  const [action, setAction] = useState<RewriteAction>(initialAction);
  const [instruction, setInstruction] = useState("");
  const [template, setTemplate] = useState({ templateTitle: "", templateContent: "" });
  const [consent, setConsent] = useState(false);
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [applying, setApplying] = useState(false);
  const [applied, setApplied] = useState(false);
  const [applyError, setApplyError] = useState("");
  const { result, error, busy, liveText, run, cancel, reset, setError } = useAiStream<RewriteGenerateResult>();
  const [showConfig, setShowConfig] = useState(false);
  const [ledgerNonce, setLedgerNonce] = useState(0);
  const [presets, setPresets] = useState<StylePreset[]>(FALLBACK_PRESETS);
  const [imitations, setImitations] = useState<StyleImitationProfile[]>([]);
  const [styleTarget, setStyleTarget] = useState("preset:ancient");

  const loadStyles = useCallback(async () => {
    try {
      const view = await api.getStyleProfile(projectId);
      if (view.presets && view.presets.length > 0) setPresets(view.presets);
      setImitations(Object.values(view.document.imitations ?? {}));
    } catch {
      // 风格档案读取失败不阻塞其他改写动作，仍可使用内置预设。
    }
  }, [api, projectId]);

  useEffect(() => { void loadStyles(); }, [loadStyles]);

  const load = useCallback(async () => {
    try {
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        api.getRewriteContextPreview(projectId, {
          chapterId: chapter.id, selection: selection.text,
        }),
      ]);
      setConfig(cfg);
      setPreview(ctx);
    } catch (err) {
      setError(messageOf(err, "读取改写配置失败。"));
    }
  }, [api, projectId, chapter.id, selection.text]);

  useEffect(() => { void load(); }, [load]);

  const generate = async () => {
    if (readOnly || busy) return;
    if (!consent) { setError("请确认发送所选片段与上下文后再改写。"); return; }
    if (action === "style" && !styleTarget) { setError("请选择目标文风。"); return; }
    setApplyError("");
    setApplied(false);
    await run(
      ({ onDelta, signal }) => api.generateRewrite(projectId, {
        chapterId: chapter.id,
        action,
        selection: selection.text,
        instruction: instruction.trim(),
        ...(template.templateContent.trim()
          ? { templateTitle: template.templateTitle.trim(), templateContent: template.templateContent.trim() }
          : {}),
        consentSendContext: true,
        ...(action === "style" ? { styleTarget } : {}),
      }, { onDelta, signal }),
      { fallback: "改写生成失败，请检查模型配置后重试。" },
    );
    setLedgerNonce((value) => value + 1);
  };

  const apply = async () => {
    if (!result || applying || readOnly) return;
    setApplying(true); setApplyError("");
    try {
      const ok = await onApply(selection, result.text);
      if (ok) setApplied(true);
      else setApplyError("改写未能应用：正文可能在生成期间发生变化，或当前编辑器状态不允许替换。");
    } finally {
      setApplying(false);
    }
  };

  const shownError = error || applyError;
  const clearOutcome = () => { reset(); setApplied(false); setApplyError(""); };

  const targetLabel = styleTarget.startsWith("imitation:")
    ? imitations.find((item) => `imitation:${item.imitationId}` === styleTarget)?.label
    : presets.find((item) => `preset:${item.id}` === styleTarget)?.label;
  const baseLabel = ACTIONS.find((item) => item.key === action)?.label ?? "改写";
  const currentLabel = action === "style" && targetLabel ? `${baseLabel}·${targetLabel}` : baseLabel;

  return (
    <ModalWindow label="选区改写" title={`选区改写 · ${currentLabel}`} panelClassName="s1-panel compliance-panel" onClose={onClose}>
      <div className="s1-section rewrite-dialog">
        <div className="s1-section-heading">
          <h4>已选中 {selection.text.length} 字（{chapter.title}）</h4>
          <button type="button" className="secondary-button" onClick={() => setShowConfig((value) => !value)}>
            {showConfig ? "收起模型设置" : "模型设置"}
          </button>
        </div>
        {showConfig && <ModelSettingsPanel api={api} readOnly={readOnly} config={config}
          onConfigChange={setConfig} projectId={projectId} ledgerRefresh={ledgerNonce} />}

        <div className="rewrite-selection" aria-label="选中的正文">
          <pre className="s1-draft-text">{selection.text}</pre>
        </div>

        <div className="rewrite-actions" role="group" aria-label="改写动作">
          {ACTIONS.map((item) => (
            <button key={item.key} type="button"
              className={`secondary-button ${action === item.key ? "is-active" : ""}`}
              aria-pressed={action === item.key} title={item.hint}
              disabled={busy}
              onClick={() => { setAction(item.key); clearOutcome(); }}>
              {item.label}
            </button>
          ))}
        </div>
        <p className="s1-hint">{ACTIONS.find((item) => item.key === action)?.hint}</p>

        {action === "style" && (
          <label className="s1-style-target-pick">目标文风
            <select aria-label="目标文风" value={styleTarget} disabled={busy}
              onChange={(event) => { setStyleTarget(event.target.value); clearOutcome(); }}>
              <optgroup label="内置预设">
                {presets.map((item) => (
                  <option key={item.id} value={`preset:${item.id}`}>{item.label}</option>
                ))}
              </optgroup>
              {imitations.length > 0 && (
                <optgroup label="参考文风（风格档案）">
                  {imitations.map((item) => (
                    <option key={item.imitationId} value={`imitation:${item.imitationId}`}>{item.label}</option>
                  ))}
                </optgroup>
              )}
            </select>
            <small>{presets.find((item) => `preset:${item.id}` === styleTarget)?.description
              ?? imitations.find((item) => `imitation:${item.imitationId}` === styleTarget)?.summary
              ?? ""}</small>
          </label>
        )}

        <details className="s1-context-block">
          <summary>将发送的上下文（{preview ? preview.totalChars : 0} 字 / 约 {preview?.estimatedPromptTokens ?? 0} token）</summary>
          {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
            <div key={block.key} className="rewrite-context-block">
              <strong>{block.label}（{block.chars} 字）</strong>
              <p>{block.text}</p>
            </div>
          )) : <p>选中的正文片段 + 本章任务与出场人物名，不发送整章。</p>}
        </details>

        <PromptTemplatePicker api={api} value={template} disabled={readOnly || busy}
          onChange={(nextTemplate) => {
            setTemplate(nextTemplate); clearOutcome();
          }}
          hint="提示词模板库：选择改写模板作为核心指令，也可不选直接填写附加要求。" />
        <label>附加要求（可选）
          <input value={instruction} maxLength={300} aria-label="改写附加要求"
            placeholder="例如：更紧张一点、保留原有对白信息"
            onChange={(event) => setInstruction(event.target.value)} />
        </label>
        <label className="s1-consent">
          <input type="checkbox" checked={consent} aria-label="确认发送所选片段与上下文"
            onChange={(event) => setConsent(event.target.checked)} />
          我确认发送选中的片段与上述上下文用于 AI 改写
        </label>
        <div className="s1-actions">
          <button type="button" className="primary-button" disabled={busy || readOnly || !config?.keyConfigured || !consent}
            onClick={() => void generate()}>
            {busy ? "改写中…" : `生成「${currentLabel}」建议`}
          </button>
          {busy && (
            <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
          )}
          {!busy && shownError && consent && !readOnly && (
            <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
          )}
          {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
          {readOnly && <span className="s1-hint">当前项目只读，只能查看，不能生成或替换。</span>}
        </div>

        <AiStreamStatus busy={busy} liveText={liveText} label="正在生成改写建议" />

        {shownError && <p className="s1-error" role="alert">{shownError}</p>}

        {result && (
          <div className="s1-result" aria-label="选区改写结果">
            <h4>改写建议（正文尚未改动）</h4>
            <p className="s1-hint">
              模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)}
              · 原 {result.originalChars} 字 → 改写 {result.rewrittenChars} 字
            </p>
            <pre className="s1-draft-text">{result.text}</pre>
            {result.filteredHits.length > 0 && <p className="s1-warn" role="status">
              命中 {result.filteredHits.length} 处禁用词（{result.filteredHits.map((hit) => hit.term).join("、")}），应用前请人工核对。
            </p>}
            {result.note && <p className="s1-hint">{result.note}</p>}
            <div className="s1-actions">
              {applied ? <span className="library-status">已替换选区并保存，可在快照面板回滚。</span> : (
                <button type="button" className="primary-button" disabled={applying || readOnly}
                  onClick={() => void apply()}>
                  {applying ? "应用中…" : "替换选区"}
                </button>
              )}
              <button type="button" className="secondary-button" onClick={onClose}>关闭</button>
            </div>
            {!applied && <p className="s1-hint">替换前会自动保存正文并创建「AI 选区改写前」快照，可随时回滚。</p>}
          </div>
        )}
        {!result && (
          <div className="modal-actions">
            <button type="button" className="secondary-button" onClick={onClose}>关闭</button>
          </div>
        )}
      </div>
    </ModalWindow>
  );
}
